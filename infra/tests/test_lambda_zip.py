"""Property-based tests for Lambda ZIP packaging.

Property 5: Lambda ZIP contains required files

For any valid alexa-skill directory containing index.js and a node_modules/
directory with installed dependencies, the packaging step SHALL produce a ZIP
file that contains index.js at the root level and all files from node_modules/.

Library: Hypothesis
Minimum iterations: 100 per property

**Validates: Requirements 6.1**
"""

import io
import os
import zipfile
from dataclasses import dataclass, field
from typing import Dict

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st


# ============================================================
# ALEXA-SKILL DIRECTORY MODEL
# ============================================================


@dataclass
class AlexaSkillDirectory:
    """Represents a valid alexa-skill directory for Lambda packaging.

    Must contain:
    - index.js (entry point)
    - node_modules/ with at least one package
    """

    index_js_content: bytes
    node_modules: Dict[str, bytes]  # path relative to node_modules/ -> content


# ============================================================
# PACKAGING LOGIC (models deploy.sh step 10 ZIP creation)
# ============================================================


def package_lambda_zip(skill_dir: AlexaSkillDirectory) -> bytes:
    """Create a ZIP file containing index.js and node_modules/.

    This models the packaging step from deploy.sh step 10:
        cd alexa-skill/
        zip -r lambda.zip index.js node_modules/

    Args:
        skill_dir: A valid AlexaSkillDirectory with index.js and node_modules.

    Returns:
        Bytes of the resulting ZIP file.
    """
    buffer = io.BytesIO()

    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        # Add index.js at root level
        zf.writestr("index.js", skill_dir.index_js_content)

        # Add all files from node_modules/
        for relative_path, content in skill_dir.node_modules.items():
            zf.writestr(f"node_modules/{relative_path}", content)

    return buffer.getvalue()


# ============================================================
# STRATEGIES
# ============================================================


# Strategy for valid JavaScript content (various sizes)
js_content_st = st.binary(min_size=1, max_size=10_000)

# Strategy for valid package/file names within node_modules
# Package names follow npm conventions: lowercase, may contain hyphens/dots
package_name_st = st.from_regex(r"[a-z][a-z0-9\-\.]{0,20}", fullmatch=True)

# Strategy for file names within packages
file_name_st = st.from_regex(r"[a-zA-Z_][a-zA-Z0-9_\-\.]{0,15}\.(js|json|md|txt)", fullmatch=True)

# Strategy for file content within node_modules
file_content_st = st.binary(min_size=0, max_size=5_000)


@st.composite
def node_modules_st(draw):
    """Generate a node_modules directory structure.

    Produces a dictionary of relative paths to file contents,
    modeling packages with nested files.
    """
    num_packages = draw(st.integers(min_value=1, max_value=5))
    modules = {}

    for _ in range(num_packages):
        pkg_name = draw(package_name_st)
        num_files = draw(st.integers(min_value=1, max_value=4))

        # Every package has at least a package.json
        modules[f"{pkg_name}/package.json"] = draw(file_content_st)

        for _ in range(num_files):
            fname = draw(file_name_st)
            content = draw(file_content_st)
            path = f"{pkg_name}/{fname}"
            modules[path] = content

    assume(len(modules) > 0)
    return modules


@st.composite
def alexa_skill_directory_st(draw):
    """Generate a valid AlexaSkillDirectory for testing."""
    index_content = draw(js_content_st)
    modules = draw(node_modules_st())

    return AlexaSkillDirectory(
        index_js_content=index_content,
        node_modules=modules,
    )


# ============================================================
# PROPERTY TESTS
# ============================================================


class TestProperty5LambdaZipContainsRequiredFiles:
    """Property 5: Lambda ZIP contains required files.

    For any valid alexa-skill directory containing index.js and a
    node_modules/ directory with installed dependencies, the packaging
    step SHALL produce a ZIP file that contains index.js at the root
    level and all files from node_modules/.

    **Validates: Requirements 6.1**
    """

    @given(skill_dir=alexa_skill_directory_st())
    @settings(max_examples=200)
    def test_zip_contains_index_js_at_root(self, skill_dir: AlexaSkillDirectory):
        """ZIP always contains index.js at root level.

        **Validates: Requirements 6.1**
        """
        zip_bytes = package_lambda_zip(skill_dir)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = zf.namelist()
            assert "index.js" in names, (
                f"index.js must be at root level in ZIP. Found: {names}"
            )

    @given(skill_dir=alexa_skill_directory_st())
    @settings(max_examples=200)
    def test_zip_contains_node_modules_entries(self, skill_dir: AlexaSkillDirectory):
        """ZIP always contains node_modules/ directory entries.

        **Validates: Requirements 6.1**
        """
        zip_bytes = package_lambda_zip(skill_dir)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = zf.namelist()
            node_modules_entries = [n for n in names if n.startswith("node_modules/")]
            assert len(node_modules_entries) > 0, (
                "ZIP must contain at least one node_modules/ entry"
            )

    @given(skill_dir=alexa_skill_directory_st())
    @settings(max_examples=200)
    def test_all_node_modules_files_present_in_zip(self, skill_dir: AlexaSkillDirectory):
        """All files from node_modules are present in the ZIP.

        **Validates: Requirements 6.1**
        """
        zip_bytes = package_lambda_zip(skill_dir)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = set(zf.namelist())

            for relative_path in skill_dir.node_modules.keys():
                expected_path = f"node_modules/{relative_path}"
                assert expected_path in names, (
                    f"Expected '{expected_path}' in ZIP. "
                    f"Found node_modules entries: "
                    f"{[n for n in names if n.startswith('node_modules/')]}"
                )

    @given(skill_dir=alexa_skill_directory_st())
    @settings(max_examples=200)
    def test_no_extra_files_in_zip(self, skill_dir: AlexaSkillDirectory):
        """No extra files outside index.js and node_modules/ are in the ZIP.

        **Validates: Requirements 6.1**
        """
        zip_bytes = package_lambda_zip(skill_dir)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = zf.namelist()

            for name in names:
                is_index = (name == "index.js")
                is_node_modules = name.startswith("node_modules/")
                assert is_index or is_node_modules, (
                    f"Unexpected file in ZIP: '{name}'. "
                    f"Only index.js and node_modules/ files are allowed."
                )

    @given(skill_dir=alexa_skill_directory_st())
    @settings(max_examples=200)
    def test_index_js_content_matches_source(self, skill_dir: AlexaSkillDirectory):
        """index.js content in ZIP matches source content.

        **Validates: Requirements 6.1**
        """
        zip_bytes = package_lambda_zip(skill_dir)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            zip_content = zf.read("index.js")
            assert zip_content == skill_dir.index_js_content, (
                f"index.js content mismatch. "
                f"Expected {len(skill_dir.index_js_content)} bytes, "
                f"got {len(zip_content)} bytes."
            )

    @given(skill_dir=alexa_skill_directory_st())
    @settings(max_examples=200)
    def test_node_modules_content_matches_source(self, skill_dir: AlexaSkillDirectory):
        """All node_modules file contents in ZIP match source contents.

        **Validates: Requirements 6.1**
        """
        zip_bytes = package_lambda_zip(skill_dir)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            for relative_path, expected_content in skill_dir.node_modules.items():
                zip_path = f"node_modules/{relative_path}"
                actual_content = zf.read(zip_path)
                assert actual_content == expected_content, (
                    f"Content mismatch for '{zip_path}'. "
                    f"Expected {len(expected_content)} bytes, "
                    f"got {len(actual_content)} bytes."
                )

    @given(skill_dir=alexa_skill_directory_st())
    @settings(max_examples=200)
    def test_zip_file_count_matches_expected(self, skill_dir: AlexaSkillDirectory):
        """ZIP contains exactly 1 (index.js) + N (node_modules files) entries.

        **Validates: Requirements 6.1**
        """
        zip_bytes = package_lambda_zip(skill_dir)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            expected_count = 1 + len(skill_dir.node_modules)
            actual_count = len(zf.namelist())
            assert actual_count == expected_count, (
                f"Expected {expected_count} files in ZIP "
                f"(1 index.js + {len(skill_dir.node_modules)} node_modules files), "
                f"got {actual_count}."
            )

    @given(skill_dir=alexa_skill_directory_st())
    @settings(max_examples=200)
    def test_zip_is_valid(self, skill_dir: AlexaSkillDirectory):
        """Produced ZIP file is always a valid ZIP archive.

        **Validates: Requirements 6.1**
        """
        zip_bytes = package_lambda_zip(skill_dir)

        # zipfile will raise BadZipFile if invalid
        assert zipfile.is_zipfile(io.BytesIO(zip_bytes)), (
            "Output must be a valid ZIP file"
        )

        # Should be able to open and read all entries without error
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            bad_file = zf.testzip()
            assert bad_file is None, (
                f"ZIP contains corrupt entry: {bad_file}"
            )


class TestProperty5SpecificScenarios:
    """Concrete examples verifying Lambda ZIP packaging.

    **Validates: Requirements 6.1**
    """

    def test_minimal_package(self):
        """Minimal alexa-skill with single dependency packages correctly."""
        skill = AlexaSkillDirectory(
            index_js_content=b'const Alexa = require("ask-sdk-core");',
            node_modules={
                "ask-sdk-core/package.json": b'{"name":"ask-sdk-core","version":"1.0.0"}',
                "ask-sdk-core/index.js": b"module.exports = {};",
            },
        )

        zip_bytes = package_lambda_zip(skill)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = sorted(zf.namelist())
            assert names == sorted([
                "index.js",
                "node_modules/ask-sdk-core/package.json",
                "node_modules/ask-sdk-core/index.js",
            ])
            assert zf.read("index.js") == b'const Alexa = require("ask-sdk-core");'

    def test_multiple_packages(self):
        """Multiple npm packages are all included in the ZIP."""
        skill = AlexaSkillDirectory(
            index_js_content=b"// Hermione Alexa Skill\n",
            node_modules={
                "ask-sdk-core/package.json": b"{}",
                "ask-sdk-core/index.js": b"module.exports = {};",
                "axios/package.json": b"{}",
                "axios/index.js": b"module.exports = {};",
                "axios/lib/axios.js": b"// axios implementation",
            },
        )

        zip_bytes = package_lambda_zip(skill)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = zf.namelist()
            # 1 index.js + 5 node_modules files = 6 total
            assert len(names) == 6
            assert "index.js" in names
            assert "node_modules/ask-sdk-core/package.json" in names
            assert "node_modules/axios/lib/axios.js" in names

    def test_large_index_js(self):
        """Large index.js content is preserved exactly."""
        large_content = b"// " + (b"x" * 50_000) + b"\n"
        skill = AlexaSkillDirectory(
            index_js_content=large_content,
            node_modules={"pkg/index.js": b"exports = {};"},
        )

        zip_bytes = package_lambda_zip(skill)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            assert zf.read("index.js") == large_content

    def test_binary_content_in_node_modules(self):
        """Binary files in node_modules are preserved correctly."""
        binary_data = bytes(range(256)) * 10
        skill = AlexaSkillDirectory(
            index_js_content=b"const x = 1;",
            node_modules={
                "native-pkg/package.json": b"{}",
                "native-pkg/build/Release/binding.node": binary_data,
            },
        )

        zip_bytes = package_lambda_zip(skill)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            assert zf.read("node_modules/native-pkg/build/Release/binding.node") == binary_data

    def test_empty_file_in_node_modules(self):
        """Empty files in node_modules are included."""
        skill = AlexaSkillDirectory(
            index_js_content=b"exports.handler = async () => {};",
            node_modules={
                "pkg/package.json": b"{}",
                "pkg/.npmignore": b"",
            },
        )

        zip_bytes = package_lambda_zip(skill)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            assert "node_modules/pkg/.npmignore" in zf.namelist()
            assert zf.read("node_modules/pkg/.npmignore") == b""
