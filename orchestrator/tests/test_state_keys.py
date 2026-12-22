from orchestrator.state import MigrationState, merge_dict


def test_plan2_keys_exist():
    keys = MigrationState.__annotations__
    for k in ("exec_path", "facts", "pl_sp", "equiv", "missing_pre", "missing_post", "sp_sig", "sp_check",
              "check_a", "check_b", "fix_rounds", "verifier_dims", "orphan_ack", "sig_all", "verifier", "cs_recompile",
              "asis_model"):
        assert k in keys, k


def test_merge_dict_keeps_both():
    assert merge_dict({"a": 1}, {"b": 2}) == {"a": 1, "b": 2}
