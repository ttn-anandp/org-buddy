from __future__ import annotations

import json

from app.graph import KnowledgeAgent
from app.index import SearchResult


class StubLlm:
    def __init__(self, answerable: bool, answer: str = "", evidence_ids=None):
        self.answerable = answerable
        self.answer = answer
        self.evidence_ids = evidence_ids
        self.rewrites = 0
        self.completions = 0

    async def complete(self, system: str, user: str, response_schema=None) -> str:
        self.completions += 1
        return json.dumps(
            {
                "answerable": self.answerable,
                "answer": self.answer,
                "evidence_ids": self.evidence_ids
                if self.evidence_ids is not None
                else [0]
                if self.answerable
                else [],
            }
        )

    async def rewrite_query(self, query: str) -> str:
        self.rewrites += 1
        return query


async def test_graph_returns_grounded_answer_with_section_citation(indexed_knowledge):
    llm = StubLlm(True, "The office is open 9:30 to 18:00, Monday to Friday.")
    agent = KnowledgeAgent(indexed_knowledge, llm)

    response = await agent.ask("What are the office hours?", "general")

    assert response["answer"].startswith("The office is open")
    assert response["retrieved"] is True
    assert any("Office Hours" in citation["section"] for citation in response["citations"])
    assert llm.rewrites == 0


async def test_graph_refuses_restricted_detail_without_rewriting(indexed_knowledge):
    llm = StubLlm(True, "Unsupported answer")
    agent = KnowledgeAgent(indexed_knowledge, llm)

    response = await agent.ask("What is the salary range for Band C?", "general")

    assert response == {"answer": "I don't know.", "citations": [], "retrieved": False}
    assert llm.rewrites == 0
    assert llm.completions == 0


async def test_graph_rewrites_once_for_unresolved_retrieval():
    class EmptyIndex:
        @staticmethod
        def is_restricted_detail_query(query, team):
            return False

        async def search(self, query, team, limit):
            return []

    llm = StubLlm(False)
    agent = KnowledgeAgent(EmptyIndex(), llm)

    response = await agent.ask("What is the company's policy on pets?", "general")

    assert response == {"answer": "I don't know.", "citations": [], "retrieved": False}
    assert llm.rewrites == 1
    assert llm.completions == 0


async def test_graph_rejects_unvalidated_citation_indices(indexed_knowledge):
    llm = StubLlm(True, "Some unsupported answer.", evidence_ids=[42])
    agent = KnowledgeAgent(indexed_knowledge, llm)

    response = await agent.ask("What are the office hours?", "general")

    assert response == {"answer": "I don't know.", "citations": [], "retrieved": False}


async def test_evidence_context_focuses_clear_single_section_questions():
    class CapturingLlm(StubLlm):
        async def complete(self, system: str, user: str, response_schema=None) -> str:
            self.evidence = json.loads(user)["evidence"]
            return await super().complete(system, user, response_schema)

    results = [
        SearchResult(
            doc_id="hr-leave-policy",
            title="Leave Policy",
            team="hr",
            date="2026-01-15",
            version="2.0",
            chapter="",
            section="Annual Leave",
            text="Full-time employees receive 24 days of paid annual leave per calendar year.",
            score=0.81,
            lexical_score=0.667,
        ),
        SearchResult(
            doc_id="all-employee-handbook",
            title="Employee Handbook 2026",
            team="all",
            date="2026-01-01",
            version="1.0",
            chapter="Pay, Benefits and Learning",
            section="Pay, Benefits and Learning",
            text="Learning days are separate from annual leave.",
            score=0.745,
            lexical_score=1.0,
        ),
        SearchResult(
            doc_id="hr-leave-policy",
            title="Leave Policy",
            team="hr",
            date="2026-01-15",
            version="2.0",
            chapter="",
            section="Sick Leave",
            text="Employees receive 12 days of paid sick leave per year.",
            score=0.641,
            lexical_score=0.333,
        ),
    ]
    llm = CapturingLlm(True, "24 days.")
    agent = KnowledgeAgent(index=None, llm=llm)

    answerable, _, _ = await agent.assess_evidence(
        "How many days of annual leave do employees get?", results
    )

    assert answerable is True
    assert len(llm.evidence) == 1
    assert llm.evidence[0]["section"] == "Annual Leave"

    await agent.assess_evidence(
        "How many days of annual leave and sick leave do employees get?", results
    )
    assert len(llm.evidence) == 3


async def test_graph_combines_purchase_threshold_and_quote_evidence():
    class PurchaseIndex:
        @staticmethod
        def is_restricted_detail_query(query, team):
            return False

        async def search(self, query, team, limit):
            return [
                SearchResult(
                    doc_id="finance-budget-approval",
                    title="Budget and Purchase Approval Guideline",
                    team="finance",
                    date="2025-11-20",
                    version="1.4",
                    chapter="",
                    section="Vendor Quotes",
                    text="Any purchase above 5,000 USD requires at least 3 written vendor quotes.",
                    score=0.60,
                    lexical_score=0.25,
                ),
                SearchResult(
                    doc_id="finance-budget-approval",
                    title="Budget and Purchase Approval Guideline",
                    team="finance",
                    date="2025-11-20",
                    version="1.4",
                    chapter="",
                    section="Approval Limits",
                    text=(
                        "Purchases under 1,000 USD need manager approval. Purchases from "
                        "1,000 to 10,000 USD need department head approval. Purchases above "
                        "10,000 USD need CFO approval."
                    ),
                    score=0.55,
                    lexical_score=0,
                ),
            ]

    llm = StubLlm(False)
    agent = KnowledgeAgent(PurchaseIndex(), llm)

    response = await agent.ask("Who must approve a 7,500 USD purchase?", "finance")

    assert "Department head" in response["answer"]
    assert "3 written vendor quotes" in response["answer"]
    assert "above 5,000 USD" in response["answer"]
    assert {citation["section"] for citation in response["citations"]} == {
        "Approval Limits",
        "Vendor Quotes",
    }
    assert response["retrieved"] is True
    assert llm.completions == 0
