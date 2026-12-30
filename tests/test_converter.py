import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/pdf-to-markdown/scripts"
sys.path.insert(0, str(SCRIPTS))
import blocks
import convert
import native
import output_utils


class ConverterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="paper conversion ")
        self.addCleanup(self.temp.cleanup)
        # macOS /var aliases and Windows short names refer to the same directory.
        self.root = Path(self.temp.name).resolve()
        self.pdf = self.root / "Example paper.pdf"
        self.pdf.write_bytes(b"%PDF-test fixture")
        self.source = self.root / "extracted"
        self.source.mkdir()
        self.md = self.source / "paper.md"
        self.md.write_text("# A paper\n", encoding="utf-8")
        self.dest = self.root / "reading copies" / "Example paper.md"

    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, str(SCRIPTS / "convert.py"),
                                 str(self.pdf), "--output-dir", str(self.dest.parent), *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result

    def test_dry_run_never_initializes_marker(self):
        args = ["convert.py", str(self.pdf), "--output-dir", str(self.dest.parent), "--dry-run"]
        with patch.object(sys, "argv", args), patch.object(convert, "cuda_probe") as probe:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(convert.main(), 0)
            probe.assert_not_called()
        self.assertFalse(self.dest.parent.exists())

    def test_existing_output_skips_without_dependencies(self):
        self.dest.parent.mkdir()
        self.dest.write_text("keep")
        args = ["convert.py", str(self.pdf), "--output-dir", str(self.dest.parent)]
        with patch.object(sys, "argv", args), patch.object(convert, "cuda_probe") as probe:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(convert.main(), 0)
            probe.assert_not_called()

    def test_a_file_name_that_the_console_cannot_show_does_not_stop_the_run(self):
        pdf = self.pdf.with_name("\u4e2d.pdf")
        pdf.write_bytes(b"%PDF")
        result = subprocess.run([sys.executable, str(SCRIPTS / "convert.py"), str(pdf), "--output-dir",
                                 str(self.dest.parent), "--dry-run"], capture_output=True,
                                env={**os.environ, "PYTHONIOENCODING": "cp1252"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("\u4e2d.pdf", result.stdout.decode("utf-8"))

    def test_nested_paths_and_duplicate_inputs(self):
        directory = self.root / "collection"
        (directory / "nested").mkdir(parents=True)
        pdf = directory / "nested/paper.PDF"
        pdf.write_bytes(b"pdf")
        pairs = convert.collect_pdfs([directory, directory])
        self.assertEqual(pairs, [(pdf, Path("nested/paper.PDF"))])

    def test_output_collisions_fail_before_conversion(self):
        other = self.root / "other"
        other.mkdir()
        pdf = other / self.pdf.name.upper()
        pdf.write_bytes(b"pdf")
        with self.assertRaisesRegex(ValueError, "collision"):
            convert.collect_pdfs([self.pdf, pdf])

    def test_asset_directory_cannot_overlap_another_document(self):
        assets = self.root / "Example paper_assets"
        assets.mkdir()
        (assets / "nested.pdf").write_bytes(b"pdf")
        with self.assertRaisesRegex(ValueError, "overlap"):
            convert.collect_pdfs([self.root])

    def test_missing_source_has_actionable_error(self):
        self.pdf.unlink()
        self.assertIn("Not a PDF", self.cli("--dry-run", expected=2).stderr)

    def test_empty_directory_is_not_silent_success(self):
        self.pdf.unlink()
        self.pdf.mkdir()
        self.assertIn("no PDF", self.cli("--dry-run", expected=2).stderr)

    def test_spaced_parenthesized_images_remain_relative(self):
        (self.source / "figure (1).png").write_bytes(b"image")
        self.md.write_text("![plot](<figure (1).png>)\n![same](figure%20%281%29.png)\n", encoding="utf-8")
        self.assertEqual(output_utils.copy_markdown(self.md, self.dest), 1)
        text = self.dest.read_text()
        self.assertEqual(text.count("<Example paper_assets/figure (1).png>"), 2)
        self.assertEqual((self.dest.parent / "Example paper_assets/figure (1).png").read_bytes(), b"image")

    def test_distinct_images_with_same_name_are_not_overwritten(self):
        for name in ("a", "b"):
            (self.source / name).mkdir()
            (self.source / name / "image.png").write_text(name)
        self.md.write_text("![](a/image.png)\n![](b/image.png)\n")
        self.assertEqual(output_utils.copy_markdown(self.md, self.dest), 2)
        self.assertEqual({p.read_text() for p in (self.dest.parent / "Example paper_assets").iterdir()}, {"a", "b"})

    def test_missing_and_escaping_assets_fail_without_replacing_old_copy(self):
        self.dest.parent.mkdir()
        self.dest.write_text("old copy")
        for reference in ("missing.png", "../Example%20paper.pdf"):
            self.md.write_text(f"![]({reference})")
            with self.assertRaises((ValueError, FileNotFoundError)):
                output_utils.publish_output(self.md, self.dest, self.pdf, {})
            self.assertEqual(self.dest.read_text(), "old copy")

    def test_publish_records_relative_source_checksum_and_settings(self):
        output_utils.publish_output(self.md, self.dest, self.pdf, {"force_ocr": True})
        record = json.loads(self.dest.with_suffix(".source.json").read_text())
        self.assertEqual((self.dest.parent / record["source_pdf"]).resolve(), self.pdf)
        self.assertEqual(record["source_sha256"], output_utils.source_checksum(self.pdf))
        self.assertEqual(record["quality_check"], "not-reviewed")
        self.assertEqual(record["settings"], {"force_ocr": True})

    def test_publish_removes_stale_assets_only_on_success(self):
        old = self.dest.parent / "Example paper_assets"
        old.mkdir(parents=True)
        (old / "old.png").write_bytes(b"old")
        self.dest.write_text("old copy")
        output_utils.publish_output(self.md, self.dest, self.pdf, {})
        self.assertFalse(old.exists())
        self.assertEqual(self.dest.read_text(), "# A paper\n")

    def test_failed_force_conversion_preserves_original(self):
        self.dest.parent.mkdir()
        self.dest.write_text("old copy")
        with patch.object(convert.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(convert.convert(self.pdf, self.dest, True, convert.DEFAULT_MARKER_PACKAGE, 1, False, False, False))
        self.assertEqual(self.dest.read_text(), "old copy")

    def test_unexpected_output_directory_is_not_replaced(self):
        self.dest.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "output type"):
            output_utils.publish_output(self.md, self.dest, self.pdf, {})
        self.assertTrue(self.dest.is_dir())

    def test_output_symlink_is_not_followed(self):
        self.dest.parent.mkdir()
        original = self.root / "unrelated.md"
        original.write_text("keep")
        try:
            self.dest.symlink_to(original)
        except OSError:
            self.skipTest("symlink creation unavailable")
        with self.assertRaisesRegex(ValueError, "symlink"):
            output_utils.publish_output(self.md, self.dest, self.pdf, {})
        self.assertEqual(original.read_text(), "keep")

    def test_publish_rolls_back_when_a_rename_fails(self):
        output_utils.publish_output(self.md, self.dest, self.pdf, {})
        previous = self.dest.with_suffix(".source.json").read_bytes()
        self.md.write_text("new copy")
        rename = Path.rename

        def fail_metadata(path, target):
            if path.name.endswith(".source.json") and path.parent.name.startswith(".marker-publish-"):
                raise OSError("simulated disk failure")
            return rename(path, target)

        with patch.object(Path, "rename", fail_metadata), self.assertRaises(OSError):
            output_utils.publish_output(self.md, self.dest, self.pdf, {})
        self.assertEqual(self.dest.read_text(), "# A paper\n")
        self.assertEqual(self.dest.with_suffix(".source.json").read_bytes(), previous)

    def test_worker_plan_is_readable_by_another_process(self):
        def worker(command, **kwargs):
            path = Path(command[command.index("--plan") + 1])
            result = subprocess.run([sys.executable, "-c", "import pathlib,sys; print(pathlib.Path(sys.argv[1]).read_text())", str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)[0]["pdf"], str(self.pdf))
            self.assertIn("--marker-package", command)
            return subprocess.CompletedProcess(command, 0)

        real_run = subprocess.run
        def fake_run(command, **kwargs):
            if command[0] == "uvx":
                with patch.object(subprocess, "run", real_run):
                    return worker(command, **kwargs)
            return real_run(command, **kwargs)

        with patch.object(convert.subprocess, "run", side_effect=fake_run):
            self.assertTrue(convert.convert_persistent([(self.pdf, Path(self.pdf.name))], self.dest.parent,
                False, convert.DEFAULT_MARKER_PACKAGE, 1, False, False, False, 10))

    def test_marker_environment_includes_undeclared_six_import(self):
        # marker-pdf 1.10.1 imports six but does not declare it; markdownify
        # 1.2 stopped pulling it in, so a bare --from environment cannot import Marker.
        command = convert.uvx_command(convert.DEFAULT_MARKER_PACKAGE, "python", "-V")
        self.assertEqual(command[:5], ["uvx", "--from", convert.DEFAULT_MARKER_PACKAGE, "--with", "six"])
        self.assertEqual(command[5:], ["python", "-V"])

    def batch_size_for(self, gpu, *extra):
        args = ["convert.py", str(self.pdf), "--output-dir", str(self.dest.parent), "--quality", "python", *extra]
        with patch.object(sys, "argv", args), patch.dict(convert.os.environ), \
                patch.object(convert.shutil, "which", return_value="uvx"), \
                patch.object(convert, "cuda_probe", return_value=(gpu, "")), \
                patch.object(convert, "convert_persistent", return_value=True) as run:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(convert.main(), 0)
        return run.call_args.args[4]

    def test_default_batch_size_follows_the_device(self):
        laptop_8gb = {"available": True, "torch": "2.8", "device": "GPU", "memory_gib": 7.67}
        small_gpu = {**laptop_8gb, "memory_gib": 3.8}
        cpu = {"available": False, "torch": "2.8", "device": None, "memory_gib": None}
        self.assertEqual(self.batch_size_for(laptop_8gb), 16)
        self.assertEqual(self.batch_size_for(small_gpu), 1)
        self.assertEqual(self.batch_size_for(cpu), 1)
        self.assertEqual(self.batch_size_for(laptop_8gb, "--minimum-memory"), 1)
        self.assertEqual(self.batch_size_for(laptop_8gb, "--batch-size", "2"), 2)

    def test_invalid_ocr_options_fail_before_dependency_setup(self):
        self.cli("--disable-ocr", "--force-ocr", "--dry-run", expected=2)


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="paper quality ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def test_weak_computers_get_the_light_engine(self):
        self.assertEqual(native.pick(free=12, threads=8), "standard")
        self.assertEqual(native.pick(free=3, threads=8), "light")
        self.assertEqual(native.pick(free=12, threads=2), "light")
        self.assertEqual(native.pick(free=0, threads=8), "light")  # the system does not say

    def test_python_pipeline_is_used_where_asked_or_needed(self):
        with patch.object(native, "packages", return_value={}):
            self.assertEqual(convert.choose_quality("auto", False), "python")
        with patch.object(native, "packages", return_value={"light": ()}):
            self.assertEqual(convert.choose_quality("auto", True), "python")
            self.assertEqual(convert.choose_quality("light", False), "light")

    def test_the_system_tells_its_free_memory_and_takes_the_limit(self):
        self.assertGreater(native.free_gib(), 0.1)
        # In a process of its own: on Windows the limit is for the one that asks, too.
        code = ("import subprocess, sys, native; "
                "sys.exit(subprocess.run([sys.executable, '-c', 'pass'], **native.limiter(50)).returncode)")
        result = subprocess.run([sys.executable, "-c", code], cwd=SCRIPTS, capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_free_memory_of_macos_counts_what_can_be_had_back(self):
        self.assertEqual(native.vm_stat_bytes(
            "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
            "Pages free:       100.\nPages active:     900.\nPages purgeable:   20.\nFile-backed pages:  30.\n"), 150 * 16384)

    def test_formats_need_the_small_programs_and_never_replace_markdown_silently(self):
        pdf, out = self.root / "paper.pdf", self.root / "out"
        pdf.write_bytes(b"%PDF")
        out.mkdir()
        (out / "paper.md").write_text("edited by hand")

        def run(*args):
            errors = io.StringIO()
            with patch.object(sys, "argv", ["convert.py", str(pdf), "--output-dir", str(out), "--format", "json", *args]), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
                try:
                    return convert.main(), errors.getvalue()
                except SystemExit as error:
                    return error.code, errors.getvalue()

        code, message = run("--quality", "python")
        self.assertEqual(code, 2)
        self.assertIn("--format json needs", message)
        with patch.object(native, "packages", return_value={"light": ()}):
            code, message = run("--quality", "light")
        self.assertEqual(code, 1)
        self.assertIn("--force", message)
        self.assertEqual((out / "paper.md").read_text(), "edited by hand")

    def test_a_limit_takes_whole_cores_first(self):
        siblings = {0: "0,4", 1: "1,5", 2: "2,6", 3: "3,7", 4: "0,4", 5: "1,5", 6: "2,6", 7: "3,7"}
        self.assertEqual(native.share(list(range(8)), siblings.get, 50), [0, 1, 2, 3])
        self.assertEqual(native.share(list(range(8)), siblings.get, 75), [0, 1, 2, 3, 4, 5])
        self.assertEqual(native.share(list(range(8)), siblings.get, 1), [0])

    def package(self):
        """An archive as a release has it, and an entry of PACKAGES for it."""
        folder = self.root / "made/programs"
        folder.mkdir(parents=True)
        (folder / "marker_single").write_text("program")
        archive = self.root / "package.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(folder, "programs")
        return archive.as_uri(), hashlib.sha256(archive.read_bytes()).hexdigest()

    def test_programs_are_downloaded_once_and_checked(self):
        url, checksum = self.package()
        cache = self.root / "cache"
        with patch.dict(native.os.environ, {"CONVERT_PDFS_CACHE": str(cache)}), \
                contextlib.redirect_stdout(io.StringIO()):
            with patch.object(native, "packages", return_value={"light": (url, "0" * 64)}):
                with self.assertRaisesRegex(ValueError, "checksum"):
                    native.install("light")
            self.assertEqual(list(cache.iterdir()), [])
            with patch.object(native, "packages", return_value={"light": (url, checksum)}):
                programs = native.install("light")
                self.assertEqual((programs / "marker_single").read_text(), "program")
                with patch.object(native.urllib.request, "urlopen", side_effect=AssertionError):
                    self.assertEqual(native.install("light"), programs)

    def test_a_zip_package_is_unpacked_too(self):
        archive = self.root / "package.zip"
        with zipfile.ZipFile(archive, "w") as files:
            files.writestr("marker-rs/marker_single.exe", "program")
        checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
        with patch.dict(native.os.environ, {"CONVERT_PDFS_CACHE": str(self.root / "cache")}), \
                contextlib.redirect_stdout(io.StringIO()), \
                patch.object(native, "packages", return_value={"light": (archive.as_uri(), checksum)}):
            self.assertEqual((native.install("light") / "marker_single.exe").read_text(), "program")

    structured: dict = {"pages": []}
    markdown = "# Paper\n![](images/figure.webp)\n"

    def convert(self, results, may_go_lighter=True, form="markdown", quality="standard"):
        """Runs convert_all with stand-ins for the programs; returns its result and what was started."""
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF")
        started = []

        def run(command, **_):
            started.append(Path(command[0]).name)
            code = results[len(started) - 1]
            if code == 0 and "--output" in command:
                with zipfile.ZipFile(command[command.index("--output") + 1], "w") as files:
                    files.writestr("markdown.md", self.markdown)
                    files.writestr("images/figure.webp", "image")
                    files.writestr("structured_content.json", json.dumps(self.structured))
            elif code == 0:
                out = Path(command[command.index("--output_dir") + 1]) / "paper"
                out.mkdir()
                (out / "paper.md").write_text("# Paper\n")
            return subprocess.CompletedProcess(command, code, "", "no memory")

        with patch.object(native, "install", return_value=self.root), \
                patch.object(native, "limiter", return_value={}), \
                patch.object(native.subprocess, "run", side_effect=run), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            done = native.convert_all([(pdf, self.root / "out/paper.md")], quality, may_go_lighter, 50, False, False, form)
        return done, started

    def test_pictures_come_out_of_the_archive(self):
        self.assertEqual(self.convert([0]), (True, ["mineru-kit"]))
        self.assertIn("<paper_assets/figure.webp>", (self.root / "out/paper.md").read_text())
        self.assertTrue((self.root / "out/paper_assets/figure.webp").is_file())
        record = json.loads((self.root / "out/paper.source.json").read_text())
        self.assertEqual(record["settings"]["quality"], "standard")

    def test_a_failure_is_tried_again_with_less_memory_only_if_auto(self):
        self.assertEqual(self.convert([1, 0]), (True, ["mineru-kit", "marker_single"]))
        self.assertEqual(json.loads((self.root / "out/paper.source.json").read_text())["settings"]["quality"], "light")
        self.assertEqual(self.convert([1], may_go_lighter=False), (False, ["mineru-kit"]))


    def test_a_format_adds_its_file_and_a_later_run_takes_it_away(self):
        document = {"pages": [{"page_idx": 0, "blocks": [
            {"type": "doc_title", "bbox": [0, 0, 1, 0.1], "level": 1, "content": "Paper"},
            {"type": "image", "bbox": [0, 0.1, 1, 0.5], "content": "", "image_source": "images/figure.webp",
             "captions": [{"content": "Figure 1."}]}]}]}
        self.structured = document
        self.assertEqual(self.convert([0], form="chunks"), (True, ["mineru-kit"]))
        out = self.root / "out"
        [chunk] = [json.loads(line) for line in (out / "paper.chunks.jsonl").read_text().splitlines()]
        self.assertEqual(chunk["images"], ["paper_assets/figure.webp"])
        self.assertTrue((out / chunk["images"][0]).is_file())
        self.assertEqual(chunk["source"], "paper.pdf")
        (out / "paper.blocks.json").write_text("the user's own")
        self.assertEqual(self.convert([0])[0], True)
        self.assertFalse((out / "paper.chunks.jsonl").exists())
        self.assertEqual((out / "paper.blocks.json").read_text(), "the user's own")

    def test_scans_writes_plain_markdown_and_finds_images_in_tables(self):
        cell = "<td style='text-align: center; word-wrap: break-word;'>"
        image = '<img src="images/figure.webp" alt="Image" width="19%" />'
        self.markdown = (
            f'<div style="text-align: center;">{image}</div>\n\n<div style="text-align: center;">Figure 1. A</div>\n\n'
            f"<table border=1 style='margin: auto; word-wrap: break-word;'><tr>{cell}{image}</td>"
            f'<td colspan="2">it\'s</td>{cell}<img src="images/made-up.webp"></td></tr></table>\n')
        self.structured = {"pages": [{"page_idx": 0, "blocks": [
            {"type": "table", "bbox": [0, 0, 1, 1], "content": f"<table><tr><td>{image}</td></tr></table>"}]}]}
        self.assertEqual(self.convert([0], form="json", quality="scans"), (True, ["mineru-kit"]))
        placed = '<img src="paper_assets/figure.webp" alt="Image" width="19%" />'
        self.assertEqual((self.root / "out/paper.md").read_text(), (
            "![](<paper_assets/figure.webp>)\n\nFigure 1. A\n\n"
            f"<table><tr><td>{placed}</td><td colspan=\"2\">it's</td>"
            '<td><img src="images/made-up.webp"></td></tr></table>\n'))
        self.assertEqual([path.name for path in (self.root / "out/paper_assets").iterdir()], ["figure.webp"])
        [block] = json.loads((self.root / "out/paper.blocks.json").read_text())["blocks"]
        self.assertEqual(block["text"], f"<table><tr><td>{placed}</td></tr></table>")

    def test_best_is_tried_once_more_after_a_crash_only(self):
        self.assertEqual(self.convert([-11, 0], quality="scans"), (True, ["mineru-kit"] * 2))
        self.assertEqual(self.convert([-11, 0], quality="best"), (True, ["mineru-kit"] * 2))
        self.assertEqual(self.convert([-11, -11], quality="best", may_go_lighter=False), (False, ["mineru-kit"] * 2))
        self.assertEqual(self.convert([1], quality="best", may_go_lighter=False), (False, ["mineru-kit"]))

    def test_a_result_without_blocks_keeps_the_old_output(self):
        self.assertTrue(self.convert([0])[0])
        self.structured = {}
        self.assertFalse(self.convert([0], form="json", may_go_lighter=False)[0])
        self.assertTrue((self.root / "out/paper.md").is_file())
        self.assertFalse((self.root / "out/paper.blocks.json").exists())


class BlockTests(unittest.TestCase):
    @staticmethod
    def text(text, page=1, **more):
        return {"page": page, "type": "text", "bbox": [0, 0, 1, 1], "text": text, **more}

    def heading(self, text, level):
        return self.text(text, type="heading", level=level)

    def test_a_paragraph_goes_on_past_a_figure_and_a_page_number(self):
        [chunk] = blocks.chunks([
            self.text("It re-"), self.text("Figure 1.", type="figure"), self.text("1", type="footer"),
            self.text("ports this.", page=2, continues_previous=True)])
        self.assertEqual(chunk["text"], "It reports this.\n\nFigure 1.")
        self.assertEqual(chunk["pages"], [1, 2])

    def test_chunks_end_at_headings_and_know_those_above(self):
        found = blocks.chunks([self.heading("Paper", 1), self.heading("Method", 2), self.text("a"),
                               self.heading("Results", 2), self.text("b")])
        self.assertEqual([c["text"] for c in found], ["# Paper\n\n## Method\n\na", "## Results\n\nb"])
        self.assertEqual([c["headings"] for c in found], [["Paper", "Method"], ["Paper", "Results"]])

    def test_long_text_is_divided_without_loss_and_tables_stay_whole(self):
        sentences = " ".join(f"Sentence number {i} is here." for i in range(300))
        table = "<table>" + "<tr><td>1. 2</td></tr>" * 300 + "</table>"
        found = blocks.chunks([self.text(sentences), self.text(table, type="table")])
        self.assertEqual(found[-1]["text"], table)
        self.assertTrue(all(len(c["text"]) <= blocks.CHUNK_CHARACTERS for c in found[:-1]))
        self.assertEqual(" ".join(c["text"] for c in found[:-1]).split(), sentences.split())

    def test_marker_blocks_have_the_real_page_and_place(self):
        document = {"page_info": {"3": {"bbox": [0, 0, 600, 800]}}, "blocks": [
            {"id": "/page/3/SectionHeader/0", "block_type": "SectionHeader", "page": 16, "bbox": [60, 80, 300, 160],
             "html": "<h3>A &lt; B</h3>", "images": {}},
            {"id": "/page/3/FigureGroup/9", "block_type": "FigureGroup", "page": 16, "bbox": [0, 0, 600, 800],
             "html": "<p><img src='x'></p><p>Figure 1.</p>", "images": {"/page/3/Figure/7": "..."}}]}
        heading, figure = blocks.from_marker(document, {"_page_3_Figure_7.jpeg": "paper_assets/_page_3_Figure_7.jpeg"})
        self.assertEqual(heading, {"page": 4, "type": "heading", "bbox": [0.1, 0.1, 0.5, 0.2], "text": "A < B", "level": 3})
        self.assertEqual((figure["text"], figure["image"]), ("Figure 1.", "paper_assets/_page_3_Figure_7.jpeg"))

    def test_marker_html_becomes_markdown_text_with_tables_as_they_are(self):
        self.assertEqual(blocks.html_text('<p>If <math>a < b</math></p><ul><li>one</li><li>x<sup>2</sup></li></ul>'),
                         "If $a < b$\n- one\n- x<sup>2</sup>")
        self.assertEqual(blocks.html_text('<p><math display="block">x</math></p>'), "$$x$$")
        table = '<table><tr><td colspan="2">a &lt; b</td></tr></table>'
        self.assertEqual(blocks.html_text(table), table)


if __name__ == "__main__":
    unittest.main()
