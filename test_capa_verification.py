
from src.db import load_analysis_data
from src.orchestrator import run_verification

df, tables = load_analysis_data()

capa_tests = [
    {
        "capa_id": "CAPA-101",
        "defect_type": "MISSING_COMPONENT",
        "scope_line": None,
        "fix_date": "2026-10-11"
    },
    {
        "capa_id": "CAPA-102",
        "defect_type": "SOLDER_BRIDGING",
        "scope_line": "L2",
        "fix_date": "2026-10-16"
    },
    {
        "capa_id": "CAPA-103",
        "defect_type": "COLD_SOLDER_JOINT",
        "scope_line": "L3",
        "fix_date": "2026-10-21"
    }
]

for test in capa_tests:
    case = {
        "defect_type": test["defect_type"],
        "scope_line": test["scope_line"],
        "target_rate": 0.01
    }

    result = run_verification(
        df=df,
        case=case,
        fix_date=test["fix_date"],
        as_of="2026-10-30",
        window_days=7
    )

    print("\n" + "=" * 65)
    print(test["capa_id"], "-", test["defect_type"])
    print("=" * 65)

    print("Verdict:", result["verdict"])
    print("Details:", result["detail"])
    print("Before:", result.get("before"))
    print("After:", result.get("after"))
    print("Reduction:", result.get("reduction"))
    print("P-value:", result.get("p_value"))
    print("Control:", result.get("control"))
