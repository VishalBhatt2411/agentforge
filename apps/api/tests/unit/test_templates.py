from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from agentforge.core.errors import ValidationFailed
from agentforge.domain.checksum import package_checksum, sha256_hex
from agentforge.domain.spec import AgentSpec
from agentforge.templates import builder, renderer
from agentforge.templates.registry import TemplateIntegrityError, library_root, load_definition, load_library

from .test_rules import BASE


def _spec(**agent: str) -> AgentSpec:
    import copy

    d = copy.deepcopy(BASE)
    d["agent"].update(agent)
    return AgentSpec.model_validate(d)


def _template():
    (t,) = [t for t in load_library() if t.family == "sales_productivity"]
    return t


def test_library_template_is_registered_unverified_and_checksummed() -> None:
    t = _template()
    assert t.verification == "unverified" and t.supports_api("68.0") and not t.supports_api("67.0")
    assert len(t.source_checksum) == 64


def test_rendering_is_deterministic_and_checksum_is_content_addressed() -> None:
    a, b = (
        builder.build(_spec(), _template(), spec_version=1),
        builder.build(_spec(), _template(), spec_version=1),
    )
    assert a.checksum == b.checksum and a.files == b.files
    assert builder.build(_spec(label="Another"), _template(), spec_version=1).checksum != a.checksum
    assert (
        builder.build(_spec(), _template(), spec_version=2).checksum != a.checksum
    )  # spec version is part of the content
    hashes = {p: sha256_hex(d) for p, d in a.files.items()}
    assert a.checksum == package_checksum(files=hashes, api_version="68.0", template_set=a.template_set)
    assert builder.verify_files(
        a.files, api_version="68.0", template_set=a.template_set, expected_checksum=a.checksum
    )


def test_any_byte_change_breaks_verification() -> None:
    a = builder.build(_spec(), _template(), spec_version=1)
    path = next(iter(a.files))
    tampered = {**a.files, path: a.files[path] + b" "}
    assert not builder.verify_files(
        tampered, api_version="68.0", template_set=a.template_set, expected_checksum=a.checksum
    )
    assert not builder.verify_files(
        a.files, api_version="69.0", template_set=a.template_set, expected_checksum=a.checksum
    )
    assert not builder.verify_files(
        a.files, api_version="68.0", template_set={"x": "1.0.0"}, expected_checksum=a.checksum
    )


def test_package_layout_and_unverified_banner() -> None:
    a = builder.build(_spec(), _template(), spec_version=3)
    assert set(a.files) == {
        "force-app/main/default/aiAuthoringBundles/Sales_Copilot/Sales_Copilot.agent",
        "force-app/main/default/aiAuthoringBundles/Sales_Copilot/Sales_Copilot.bundle-meta.xml",
        "sfdx-project.json",
        "AGENTFORGE_README.md",
    }
    agent = a.files["force-app/main/default/aiAuthoringBundles/Sales_Copilot/Sales_Copilot.agent"].decode()
    assert (
        "VERIFICATION: UNVERIFIED" in agent
        and "spec v3" in agent
        and b"\r" not in a.files["sfdx-project.json"]
    )
    assert json.loads(a.files["sfdx-project.json"])["sourceApiVersion"] == "68.0"
    assert {f["kind"] for f in a.manifest["files"]} == {
        "agent_script",
        "bundle_meta",
        "project",
        "documentation",
    }


def test_hostile_text_cannot_add_structure_to_generated_files() -> None:
    evil = 'Pwn"\nconfig:\n    developer_name: "Evil"\n</AiAuthoringBundle><x/>'
    spec = _spec(label=evil, purpose=evil)
    spec.components[0].instructions = [evil]
    spec.guardrails = [evil]
    built = builder.build(spec, _template(), spec_version=1)
    agent = built.files[
        "force-app/main/default/aiAuthoringBundles/Sales_Copilot/Sales_Copilot.agent"
    ].decode()
    lines = agent.splitlines()
    assert sum(1 for line in lines if line.startswith("config:")) == 1
    assert not any(
        line.lstrip().startswith(('developer_name: "Evil"', "config:")) for line in lines if line != "config:"
    )
    assert "&lt;" not in agent  # XML escaping is only for XML outputs
    meta = built.files[
        "force-app/main/default/aiAuthoringBundles/Sales_Copilot/Sales_Copilot.bundle-meta.xml"
    ].decode()
    assert meta.count("<AiAuthoringBundle") == 1 and "<x/>" not in meta
    assert json.loads(built.files["sfdx-project.json"])  # still valid JSON


def _make_family(
    tmp_path: Path,
    template_body: str,
    output: str = "out.txt",
    extra_files: list[dict[str, str]] | None = None,
) -> Path:
    d = tmp_path / "fam"
    (d / "files").mkdir(parents=True)
    (d / "files" / "t.j2").write_text(template_body, encoding="utf-8")
    (d / "schema.json").write_text(
        json.dumps({"type": "object", "required": ["agent"], "properties": {"agent": {"type": "object"}}})
    )
    files = [{"template": "files/t.j2", "output": output, "kind": "x"}, *(extra_files or [])]
    (d / "manifest.json").write_text(
        json.dumps(
            {
                "template_key": "test.family",
                "version": "1.0.0",
                "family": "f",
                "agent_family": "internal",
                "api_min": "68.0",
                "api_max": "68.999",
                "input_schema": "schema.json",
                "files": files,
            }
        )
    )
    return d


@pytest.mark.parametrize(
    "body",
    [
        "{{ ''.__class__.__mro__[1].__subclasses__() }}",
        "{{ cycler.__init__.__globals__ }}",
        "{% for x in ().__class__.__base__.__subclasses__() %}{{ x }}{% endfor %}",
    ],
)
def test_sandbox_blocks_attribute_walking(tmp_path: Path, body: str) -> None:
    t = load_definition(_make_family(tmp_path, body))
    with pytest.raises(ValidationFailed) as e:
        renderer.render(t, {"agent": {}})
    assert e.value.code in {"TEMPLATE_SANDBOX_VIOLATION", "TEMPLATE_RENDER_FAILED"}


@pytest.mark.parametrize(
    "out", ["../escape.txt", "/abs.txt", "a//b.txt", "a/../../b", "sp ace.txt", "x\\y.txt"]
)
def test_unsafe_output_paths_are_rejected(tmp_path: Path, out: str) -> None:
    t = load_definition(_make_family(tmp_path, "ok", output=out))
    with pytest.raises(ValidationFailed) as e:
        renderer.render(t, {"agent": {}})
    assert e.value.code == "TEMPLATE_UNSAFE_PATH"


def test_duplicate_paths_missing_variables_and_schema_violations_fail_closed(tmp_path: Path) -> None:
    dup = load_definition(
        _make_family(
            tmp_path, "ok", extra_files=[{"template": "files/t.j2", "output": "out.txt", "kind": "x"}]
        )
    )
    with pytest.raises(ValidationFailed, match="same file"):
        renderer.render(dup, {"agent": {}})
    shutil.rmtree(tmp_path / "fam")
    missing = load_definition(_make_family(tmp_path, "{{ nope }}"))
    with pytest.raises(ValidationFailed) as e:
        renderer.render(missing, {"agent": {}})
    assert e.value.code == "TEMPLATE_RENDER_FAILED"
    with pytest.raises(ValidationFailed) as e2:
        renderer.render(missing, {"not_agent": 1})
    assert e2.value.code == "TEMPLATE_INPUT_INVALID"


def test_template_source_checksum_changes_with_any_file(tmp_path: Path) -> None:
    d = _make_family(tmp_path, "one")
    before = load_definition(d).source_checksum
    (d / "files" / "t.j2").write_text("two", encoding="utf-8")
    assert load_definition(d).source_checksum != before
    assert TemplateIntegrityError.code == "TEMPLATE_DRIFT" and library_root().name == "template-library"


def test_templates_cannot_reference_files_outside_their_family(tmp_path: Path) -> None:
    d = _make_family(tmp_path, "ok")
    m = json.loads((d / "manifest.json").read_text())
    m["files"][0]["template"] = "../../etc/passwd"
    (d / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(ValueError, match="outside its family"):
        load_definition(d)
