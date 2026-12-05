import pytest
import web.printpage as mod

CASES = [
    ("prt_row_accumulate", (1,)),
    ("prt_header_repeat", (1,)),
    ("prt_page_number", (1,)),
    ("prt_scale_apply", (1,)),
    ("prt_config_keep", (1,)),
    ("prt_preview_match", (1,)),
    ("load_printpage", (1,)),
    ("build_printpage", (1,)),
    ("render_printpage", (1,)),
    ("validate_printpage", (1,)),
    ("metrics_printpage", (1,)),
    ("audit_printpage", (1,)),
    ("fallback_printpage", (1,)),
    ("determinism_printpage", (1,)),
    ("replay_printpage", (1,)),
]

@pytest.mark.parametrize("fn_name,args", CASES)
def test_contract(fn_name, args):
    fn = getattr(mod, fn_name)
    assert fn(*args) is not None
