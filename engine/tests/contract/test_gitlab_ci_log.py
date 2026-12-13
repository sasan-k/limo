"""A failed GitLab pipeline reaches the fix pass with each failed job's log tail: the agent has no GitLab
login, so it cannot open the job's page itself."""

import httpx

from limo.hosts.ci_log import log_tail
from tests.contract.test_repo_hosts import GL_PROJECT, make_host, project_for

LOG = (
    "\x1b[32;1mRunning tests\x1b[0;m\nsection_start:1700000000:step_script\r\n"
    + "\n".join(f"line {i}" for i in range(100))
    + "\nFAILED tests/test_roles.py::test_reserved_slug - assert 201 == 422\n"
)


def test_a_failed_pipeline_brings_each_failed_jobs_log_tail(respx_mock):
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
    respx_mock.get(f"{GL_PROJECT}/jobs/11/trace").mock(return_value=httpx.Response(200, text=LOG))

    status = make_host("gitlab").merge_request_status(project_for("gitlab"), 7)

    assert status.ci == "failed"
    (job,) = status.ci_failed
    assert job.startswith("acceptance — https://gitlab.test/j/11\nLast lines of its log:")
    assert "FAILED tests/test_roles.py::test_reserved_slug - assert 201 == 422" in job
    assert "line 99" in job and "line 10\n" not in job  # only the tail
    assert "\x1b" not in job and "section_start" not in job


def test_the_log_tail_is_cut_to_its_last_lines_and_characters():
    assert log_tail("a\n\nb\nc", lines=2) == "b\nc"
    assert len(log_tail("x" * 10_000)) == 4000
