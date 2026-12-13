"""A failed GitLab pipeline reaches the fix pass with every failure of each failed job: its failed tests from
the pipeline's test report and every failure block of its log, then the log's last lines. The agent has no
GitLab login, so it cannot open the job's page itself (TKT-46: 2 failures, the tail showed one)."""

import httpx

from limo.hosts.ci_log import failed_cases, failure_blocks, log_tail
from tests.contract.test_repo_hosts import GL_PROJECT, make_host, project_for

LOG = (
    "\x1b[32;1mRunning tests\x1b[0;m\nsection_start:1700000000:step_script\r\n"
    + "\n".join(f"line {i}" for i in range(50))
    + "\nFAILED features/roles.feature:12 Old message is kept - expected 'role exists' got 'slug taken'\n"
    + "\n".join(f"line {i}" for i in range(50, 150))
    + "\nFAILED tests/test_roles.py::test_reserved_slug - assert 201 == 422\n2 failed, 310 passed\n"
)
REPORT = {
    "test_suites": [
        {
            "name": "acceptance",
            "test_cases": [
                {"status": "success", "name": "creates a role"},
                {
                    "status": "failed",
                    "name": "Old message is kept",
                    "classname": "roles",
                    "file": "features/roles.feature",
                    "system_output": "expected 'role exists'\n  got 'slug taken'",
                },
                {
                    "status": "error",
                    "name": "lookup role",
                    "classname": "roles",
                    "system_output": "KeyError: 'lookup'",
                },
            ],
        },
        {"name": "unit", "test_cases": [{"status": "failed", "name": "other job's test"}]},
    ]
}


def _mr(respx_mock, report: httpx.Response) -> None:
    mr = {"state": "opened", "sha": "abc", "head_pipeline": {"id": 5, "status": "failed", "sha": "abc"}}
    respx_mock.get(f"{GL_PROJECT}/merge_requests/7").mock(return_value=httpx.Response(200, json=mr))
    respx_mock.get(f"{GL_PROJECT}/merge_requests/7/approvals").mock(
        return_value=httpx.Response(200, json={"approved": False})
    )
    respx_mock.get(f"{GL_PROJECT}/merge_requests/7/notes?sort=asc&per_page=100&page=1").mock(
        return_value=httpx.Response(200, json=[])
    )
    jobs = [{"id": 11, "name": "acceptance", "web_url": "https://gitlab.test/j/11"}]
    respx_mock.get(f"{GL_PROJECT}/pipelines/5/jobs?scope[]=failed").mock(
        return_value=httpx.Response(200, json=jobs)
    )
    respx_mock.get(f"{GL_PROJECT}/pipelines/5/test_report").mock(return_value=report)
    respx_mock.get(f"{GL_PROJECT}/jobs/11/trace").mock(return_value=httpx.Response(200, text=LOG))


def test_a_failed_job_brings_its_failed_tests_and_every_failure_of_its_log(respx_mock):
    _mr(respx_mock, httpx.Response(200, json=REPORT))
    status = make_host("gitlab").merge_request_status(project_for("gitlab"), 7)
    assert status.ci == "failed"
    (job,) = status.ci_failed
    assert job.startswith(
        "acceptance — https://gitlab.test/j/11\nFailed tests (2, from the pipeline's test report):"
    )
    assert (
        "- Old message is kept (roles · features/roles.feature): expected 'role exists' got 'slug taken'"
        in job
    )
    assert "- lookup role (roles): KeyError: 'lookup'" in job
    assert "other job's test" not in job  # another job's suite
    blocks = job.split("Failure lines from its log:")[1].split("Last lines of its log:")[0]
    assert "Old message is kept" in blocks and "test_reserved_slug" in blocks  # the early one too
    assert "line 0\n" not in job
    assert "\x1b" not in job and "section_start" not in job


def test_without_a_test_report_the_log_still_brings_every_failure(respx_mock):
    _mr(respx_mock, httpx.Response(404, json={"message": "404 Not found"}))
    (job,) = make_host("gitlab").merge_request_status(project_for("gitlab"), 7).ci_failed
    assert "Failed tests" not in job
    assert "Old message is kept" in job and "test_reserved_slug" in job


def test_failure_blocks_keep_each_failure_with_a_little_context_in_order():
    log = "a\nb\nc\nFAILED one\nd\n" + "\n".join("x" for _ in range(30)) + "\nAssertionError: two\ne"
    text = failure_blocks(log)
    assert text.index("FAILED one") < text.index("AssertionError: two")
    assert "b\nc\nFAILED one" in text and "…" in text
    assert failure_blocks("all good\n10 passed") == ""


def test_failed_cases_are_capped():
    many = {
        "test_suites": [
            {"name": "s", "test_cases": [{"status": "failed", "name": f"t{i}"} for i in range(25)]}
        ]
    }
    text = failed_cases(many, "s")
    assert text.startswith("Failed tests (25,") and "- t19" in text and "- t20" not in text
    assert "… and 5 more" in text
    assert failed_cases(many, "other") == ""


def test_the_log_tail_is_cut_to_its_last_lines_and_characters():
    assert log_tail("a\n\nb\nc", lines=2) == "b\nc"
    assert len(log_tail("x" * 10_000)) == 4000


def test_a_failed_github_check_brings_the_failures_it_annotated(respx_mock):
    from tests.contract.test_repo_hosts import GH_REPO

    pull = {"merged": False, "state": "open", "head": {"sha": "abc"}, "auto_merge": None}
    respx_mock.get(f"{GH_REPO}/pulls/7").mock(return_value=httpx.Response(200, json=pull))
    respx_mock.get(f"{GH_REPO}/pulls/7/reviews").mock(return_value=httpx.Response(200, json=[]))
    runs = {
        "check_runs": [
            {
                "id": 9,
                "name": "acceptance",
                "status": "completed",
                "conclusion": "failure",
                "html_url": "https://github.test/r/9",
                "output": {"annotations_count": 2},
            }
        ]
    }
    respx_mock.get(f"{GH_REPO}/commits/abc/check-runs").mock(return_value=httpx.Response(200, json=runs))
    notes = [
        {
            "path": "features/roles.feature",
            "start_line": 12,
            "annotation_level": "failure",
            "message": "expected\n x",
        },
        {
            "path": ".github",
            "start_line": 1,
            "annotation_level": "notice",
            "message": "Node 20 is deprecated",
        },
    ]
    respx_mock.get(f"{GH_REPO}/check-runs/9/annotations").mock(return_value=httpx.Response(200, json=notes))
    (job,) = make_host("github").merge_request_status(project_for("github"), 7).ci_failed
    assert job == (
        "acceptance — https://github.test/r/9\nFailures it reported:\n- features/roles.feature:12: expected x"
    )
