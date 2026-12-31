#!/usr/bin/env python3
# File: tests/test_snapshot_parse.py
"""Reading a snapshot: manifest, partition order, deleted ids, query syntax."""

from __future__ import annotations

import csv
import gzip
import io

import pytest
from _snapshot_fixture import make_snapshot
from openalex_local._build.loader import verify_snapshot
from openalex_local._build.parse import normalize_work_id, parse_work
from openalex_local._build.snapshot import (
    S3_WORKS_URL,
    iter_deleted_ids,
    iter_records,
    list_partitions,
    read_manifest,
)
from openalex_local._core.backends.sqlite import websearch_to_fts5


class TestManifestAndPartitions:
    def test_s3_works_url_is_the_current_jsonl_prefix(self):
        # Arrange
        expected = "s3://openalex/data/jsonl/works/"
        # Act
        actual = S3_WORKS_URL
        # Assert
        assert actual == expected

    def test_read_manifest_returns_release_and_record_count(self, tmp_path):
        # Arrange
        snap = make_snapshot(tmp_path, release="2026-10-14")
        # Act
        manifest = read_manifest(snap)
        # Assert
        assert (manifest.release, manifest.record_count) == ("2026-10-14", 5)

    def test_list_partitions_returns_oldest_partition_first(self, tmp_path):
        # Arrange
        snap = make_snapshot(tmp_path)
        # Act
        names = [p.parent.name for p in list_partitions(snap)]
        # Assert
        assert names == ["updated_date=2026-01-01", "updated_date=2026-02-01"]

    def test_iter_records_yields_every_record_of_a_partition(self, tmp_path):
        # Arrange
        first = list_partitions(make_snapshot(tmp_path))[0]
        # Act
        ids = [r["id"] for r in iter_records(first)]
        # Assert
        assert ids == [f"https://openalex.org/W{i}" for i in (1, 2, 3)]

    def test_iter_records_counts_a_bad_line_instead_of_failing(self, tmp_path):
        # Arrange
        path = tmp_path / "part.gz"
        with gzip.open(path, "wt") as handle:
            handle.write('{"id": "W1"}\nnot json\n')
        bad: list = []
        # Act
        rows = list(iter_records(path, bad))
        # Assert
        assert (len(rows), len(bad)) == (1, 1)

    def test_verify_snapshot_passes_on_a_complete_copy(self, tmp_path):
        # Arrange
        snap = make_snapshot(tmp_path)
        # Act
        problems = verify_snapshot(snap)
        # Assert
        assert problems == []

    def test_verify_snapshot_reports_a_missing_partition(self, tmp_path):
        # Arrange
        snap = make_snapshot(tmp_path)
        list_partitions(snap)[1].unlink()
        # Act
        problems = verify_snapshot(snap)
        # Assert
        assert problems == ["missing updated_date=2026-02-01/part_0000.gz"]

    def test_verify_snapshot_reports_a_truncated_partition(self, tmp_path):
        # Arrange
        snap = make_snapshot(tmp_path)
        part = list_partitions(snap)[0]
        part.write_bytes(part.read_bytes()[:10])
        # Act
        problems = verify_snapshot(snap)
        # Assert
        assert problems[0].startswith("size mismatch")


class TestDeletedIds:
    def test_deleted_ids_file_is_read_and_ids_normalized(self, tmp_path):
        # Arrange
        snap = make_snapshot(tmp_path)
        # Act
        ids = list(iter_deleted_ids(snap))
        # Assert
        assert ids == ["W3", "W999"]

    def test_legacy_merged_ids_layout_is_also_read(self, tmp_path):
        # Arrange
        snap = make_snapshot(tmp_path / "works")
        legacy = tmp_path / "merged_ids" / "works"
        legacy.mkdir(parents=True)
        buf = io.StringIO()
        csv.writer(buf).writerows(
            [["merge_date", "id", "merge_into_id"], ["2025-01-01", "W77", "W78"]]
        )
        with gzip.open(legacy / "2025-01-01.csv.gz", "wt") as handle:
            handle.write(buf.getvalue())
        # Act
        ids = list(iter_deleted_ids(snap))
        # Assert
        assert ids == ["W3", "W999", "W77"]

    def test_deleted_ids_with_unknown_header_raise_value_error(self, tmp_path):
        # Arrange
        snap = make_snapshot(tmp_path)
        with gzip.open(snap / "deleted_ids.csv.gz", "wt") as handle:
            handle.write("foo,bar\n1,2\n")
        # Act
        reading = pytest.raises(ValueError, match="no work-id column")
        # Assert
        with reading:
            list(iter_deleted_ids(snap))

    @pytest.mark.parametrize("raw", ["https://openalex.org/W5", "w5", " W5 "])
    def test_normalize_work_id_returns_bare_upper_case_id(self, raw):
        # Arrange
        expected = "W5"
        # Act
        actual = normalize_work_id(raw)
        # Assert
        assert actual == expected


class TestParse:
    def test_parse_work_strips_url_prefixes(self, sample_work_data):
        # Arrange
        data = sample_work_data
        # Act
        row = parse_work(data)
        # Assert
        assert (row["openalex_id"], row["doi"]) == ("W2741809807", "10.7717/peerj.4375")

    def test_parse_work_reconstructs_the_abstract(self, sample_work_data):
        # Arrange
        data = sample_work_data
        # Act
        row = parse_work(data)
        # Assert
        assert row["abstract"].startswith("Despite growing")


class TestWebsearchToFts5:
    @pytest.mark.parametrize(
        "query, expected",
        [
            ("neural networks", '"neural" AND "networks"'),
            ('"place cells"', '"place cells"'),
            ("memory or sleep", '("memory" OR "sleep")'),
            ("hippocampus -place", '("hippocampus") NOT "place"'),
            ("covid-19:", '"covid-19:"'),
            ("", None),
            ("-only", None),
        ],
    )
    def test_websearch_query_translates_to_quoted_fts5(self, query, expected):
        # Arrange
        text = query
        # Act
        actual = websearch_to_fts5(text)
        # Assert
        assert actual == expected


# EOF
