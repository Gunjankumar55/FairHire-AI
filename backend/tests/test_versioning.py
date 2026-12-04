from app.database.versioning import SemanticVersionCode, bump_major, bump_minor, format_version


def test_semantic_versions_preserve_major_minor_and_legacy_integer_values():
    version_type = SemanticVersionCode()

    assert version_type.process_bind_param("1.1", None) == 1001
    assert version_type.process_result_value(1001, None) == "1.1"
    assert version_type.process_result_value(1, None) == "1.0"
    assert format_version(1002) == "1.2"


def test_semantic_version_bumps():
    assert bump_minor("1.0") == "1.1"
    assert bump_minor("1.9") == "1.10"
    assert bump_major("1.10") == "2.0"
