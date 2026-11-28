"""Learning loop: a verified fix becomes institutional memory.

When a corrective action is VERIFIED, the case (root cause, CAPA that worked, measured
outcome) is appended to a per-session file in data/sessions/. load_all() merges that file into
past_cases, so the Memory agent retrieves it the next time a similar defect appears.
The original past_cases.csv is never modified, and reset_learned() restores the demo.
"""
import pandas as pd

from src.data_loader import DATA_DIR

SESSION_DIR = DATA_DIR / "sessions"   # one file per browser session, so visitors never see each other's cases
COLUMNS = ["case_id", "date", "line", "defect_type", "root_cause", "capa_taken", "outcome"]


def _file(sid):
    safe = "".join(ch for ch in str(sid) if ch.isalnum())[:32] or "default"
    return SESSION_DIR / f"{safe}.csv"


def learned_cases(sid="default"):
    f = _file(sid)
    if not f.exists():
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_csv(f)
    df["date"] = pd.to_datetime(df["date"], errors="coerce", format="mixed")
    return df


def learned_count(sid="default"):
    return len(learned_cases(sid))


def build_learned_row(report, approvals, verification):
    case = report["case"]
    top = report["hypotheses"]["hypotheses"][0]
    approved = [a["description"] for a in report["capa"]["actions"] if approvals.get(a["ticket_id"]) == "APPROVED"]
    when = pd.Timestamp(verification["fix_date"]) + pd.Timedelta(days=verification["days_compared"])
    return {
        "case_id": "LC-" + case["case_id"].replace("CASE-", ""),
        "date": when.date().isoformat(),
        "line": case["affected_lines"][0],
        "defect_type": case["defect_type"],
        "root_cause": f"{top['title']}: {top['root_cause']}"[:400],
        "capa_taken": "; ".join(approved)[:600],
        "outcome": (f"Verified by DefectTrace: defect rate {verification['before']['rate']:.1%} -> "
                    f"{verification['after']['rate']:.1%} ({verification['reduction']:.0%} reduction, p={verification['p_value']})"),
    }


def save_learned_case(report, approvals, verification, sid="default"):
    """Returns (saved, row). saved is False if the case was already learned or was not verified."""
    if verification.get("verdict") != "VERIFIED" or not report["hypotheses"]["hypotheses"]:
        return False, None
    row = build_learned_row(report, approvals, verification)
    existing = learned_cases(sid)
    if row["case_id"] in set(existing["case_id"]):
        return False, row
    out = pd.concat([existing, pd.DataFrame([row])], ignore_index=True)
    out["date"] = pd.to_datetime(out["date"], format="mixed").dt.strftime("%Y-%m-%d")   # one uniform format on disk
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    out.to_csv(_file(sid), index=False)
    return True, row


def reset_learned(sid="default"):
    f = _file(sid)
    if f.exists():
        f.unlink()


def with_learned(tables, sid="default"):
    """Copy of `tables` whose past_cases also contains this session's learned cases."""
    learned = learned_cases(sid)
    if learned.empty:
        return tables
    return {**tables, "past_cases": pd.concat([tables["past_cases"], learned], ignore_index=True)}
