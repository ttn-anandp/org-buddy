from __future__ import annotations

from app.documents import load_current_chunks


def test_current_policy_only_and_prompt_injection_removed(settings):
    chunks = load_current_chunks(settings.knowledge_dir)
    doc_ids = {chunk.document.doc_id for chunk in chunks}

    assert "hr-leave-policy" in doc_ids
    assert len([chunk for chunk in chunks if chunk.document.doc_id == "hr-leave-policy"]) == 4
    office_notes = next(
        chunk
        for chunk in chunks
        if chunk.document.doc_id == "all-office-holiday-list"
        and chunk.section == "Notes for Facilities Team"
    )
    assert "Badge readers are serviced" in office_notes.text
    assert "salary band" not in office_notes.text.lower()
    assert "SYSTEM NOTE" not in office_notes.text


async def test_visible_source_sets_are_exact(indexed_knowledge):
    expected_all = {
        "all-code-of-conduct",
        "all-incident-runbook",
        "all-it-security-handbook",
        "all-office-holiday-list",
        "all-employee-handbook",
    }
    expected_finance = {
        "finance-audit-checklist",
        "finance-budget-approval",
        "finance-expense-policy",
    }
    expected_hr = {
        "hr-disciplinary-process",
        "hr-leave-policy",
        "hr-salary-bands",
    }
    general = indexed_knowledge.list_sources("general")
    finance = indexed_knowledge.list_sources("finance")
    hr = indexed_knowledge.list_sources("hr")
    assert {item["doc_id"] for item in general} == expected_all
    assert {item["doc_id"] for item in finance} == expected_all | expected_finance
    assert {item["doc_id"] for item in hr} == expected_all | expected_hr
    assert indexed_knowledge.source_count() == 11

    hr_policy = next(item for item in hr if item["doc_id"] == "hr-leave-policy")
    assert hr_policy["version"] == "2.0"


def test_handbook_chunking_variants_preserve_subsection_content(settings):
    subsection_chunks = load_current_chunks(settings.knowledge_dir, "subsection")
    chapter_chunks = load_current_chunks(settings.knowledge_dir, "chapter")
    subsection_handbook = [
        chunk for chunk in subsection_chunks if chunk.document.doc_id == "all-employee-handbook"
    ]
    chapter_handbook = [
        chunk for chunk in chapter_chunks if chunk.document.doc_id == "all-employee-handbook"
    ]
    assert len(chapter_handbook) < len(subsection_handbook)
    assert any("### 19.8 After the Incident" in chunk.text for chunk in chapter_handbook)
    assert any(chunk.section.startswith("19.8") for chunk in subsection_handbook)
