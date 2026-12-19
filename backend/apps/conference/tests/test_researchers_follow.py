from __future__ import annotations

from urllib.parse import quote

import pytest

from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.conference.models import Follow, Submission, SubmissionLike, SubmissionStatus
from apps.conference.tests.conftest import auth_headers, guest_headers
from apps.labs.models import Experiment, ExperimentStatus
from apps.quizzes.models import ExperimentProgress, ProgressStatus

pytestmark = pytest.mark.django_db

SAMPLE_CONFIG = {"algorithm": "FCFS", "quantum": 2, "context_switch": 0}


def test_researcher_profile_case_insensitive_progress_submissions_and_flags(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    target = make_user("AliceLab")
    viewer = make_user("Viewer1")
    follower_active = make_user("FollowAct")
    follower_inactive = make_user("FollowIn", is_active=False)
    follower_deleted = make_user("FollowFDel", deleted=True)
    following_inactive = make_user("FollowGIn", is_active=False)
    following_deleted = make_user("FollowDel", deleted=True)
    following_active = make_user("FollowTar")
    korean_user = make_user("연구원하나")

    exp_type = make_experiment_type("cpu_scheduler")
    building = Building.objects.create(
        slug="os-prof",
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot="slot-os",
        color="#FF7F2A",
    )
    pub1 = Experiment.objects.create(
        slug="pub-exp-1",
        building=building,
        type=exp_type,
        title="공개 실험 1",
        status=ExperimentStatus.PUBLISHED,
    )
    pub2 = Experiment.objects.create(
        slug="pub-exp-2",
        building=building,
        type=exp_type,
        title="공개 실험 2",
        status=ExperimentStatus.PUBLISHED,
    )
    draft_exp = Experiment.objects.create(
        slug="draft-exp-1",
        building=building,
        type=exp_type,
        title="초안 실험",
        status=ExperimentStatus.DRAFT,
    )

    ExperimentProgress.objects.create(
        user=target,
        experiment=pub1,
        status=ProgressStatus.COMPLETED,
    )
    ExperimentProgress.objects.create(
        user=target,
        experiment=pub2,
        status=ProgressStatus.IN_PROGRESS,
    )
    ExperimentProgress.objects.create(
        user=target,
        experiment=draft_exp,
        status=ProgressStatus.COMPLETED,
    )

    # 7 accepted submissions + 1 reviewing -> profile must show latest 6 accepted only
    created_subs = []
    for i in range(7):
        created_subs.append(
            Submission.objects.create(
                user=target,
                title=f"채택 {i}",
                abstract=f"초록 {i}",
                type=exp_type,
                config=SAMPLE_CONFIG,
                status=SubmissionStatus.ACCEPTED,
            )
        )
    Submission.objects.create(
        user=target,
        title="검토 중 미노출",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    SubmissionLike.objects.create(submission=created_subs[-1], user=viewer)

    # Active & inactive/deleted follow edges (both flags tested for followers & following)
    Follow.objects.create(follower=follower_active, following=target)
    Follow.objects.create(follower=viewer, following=target)
    Follow.objects.create(follower=follower_inactive, following=target)
    Follow.objects.create(follower=follower_deleted, following=target)
    Follow.objects.create(follower=target, following=following_active)
    Follow.objects.create(follower=target, following=following_inactive)
    Follow.objects.create(follower=target, following=following_deleted)

    # 1. Anonymous lookup (case-insensitive)
    res_anon = api_client.get("/api/v1/researchers/alicelab")
    assert res_anon.status_code == 200
    data = res_anon.json()["data"]
    assert data["nickname"] == "AliceLab"
    assert data["joined_at"] is not None
    assert data["progress"] == {"completed": 1, "total": 2}
    assert data["followers_count"] == 2
    assert data["following_count"] == 1
    assert data["is_following"] is None
    assert data["is_me"] is False
    assert [s["id"] for s in data["accepted_submissions"]] == [
        s.id for s in reversed(created_subs[1:])
    ]
    assert all(s["liked_by_me"] is False for s in data["accepted_submissions"])

    # 2. Logged-in viewer who follows target and liked latest submission
    res_viewer = api_client.get("/api/v1/researchers/ALICELAB", **auth_headers(viewer))
    assert res_viewer.status_code == 200
    vdata = res_viewer.json()["data"]
    assert vdata["is_following"] is True
    assert vdata["is_me"] is False
    assert vdata["accepted_submissions"][0]["liked_by_me"] is True
    assert vdata["accepted_submissions"][1]["liked_by_me"] is False

    # 3. Own profile -> is_me=True, is_following=False
    res_me = api_client.get("/api/v1/researchers/AliceLab", **auth_headers(target))
    assert res_me.status_code == 200
    assert res_me.json()["data"]["is_me"] is True
    assert res_me.json()["data"]["is_following"] is False

    # 4. Korean URL-encoded nickname
    res_ko = api_client.get(f"/api/v1/researchers/{quote(korean_user.nickname)}")
    assert res_ko.status_code == 200
    assert res_ko.json()["data"]["nickname"] == "연구원하나"

    # 5. Inactive / deleted / missing -> 404
    assert api_client.get("/api/v1/researchers/FollowIn").status_code == 404
    assert api_client.get("/api/v1/researchers/FollowDel").status_code == 404
    assert api_client.get("/api/v1/researchers/nobody_here").status_code == 404

    # 6. Guest token -> 401; disallowed method -> 405
    assert api_client.get("/api/v1/researchers/AliceLab", **guest_headers()).status_code == 401
    assert (
        api_client.post(
            "/api/v1/researchers/AliceLab", data={}, format="json", **auth_headers(viewer)
        ).status_code
        == 405
    )


def test_follow_unfollow_and_me_lists_with_cursor_and_inactive_filtering(
    api_client,
    make_user,
) -> None:
    alice = make_user("FollowA")
    bob = make_user("FollowB")
    carol = make_user("FollowC")
    inactive = make_user("FollowOff", is_active=False)
    deleted = make_user("FollowRm", deleted=True)

    # Auth / Guest / Method checks
    assert api_client.post("/api/v1/researchers/FollowB/follow").status_code == 401
    assert api_client.delete("/api/v1/researchers/FollowB/follow").status_code == 401
    assert (
        api_client.post("/api/v1/researchers/FollowB/follow", **guest_headers()).status_code == 401
    )
    assert (
        api_client.get("/api/v1/researchers/FollowB/follow", **auth_headers(alice)).status_code
        == 405
    )
    assert api_client.get("/api/v1/me/following").status_code == 401
    assert api_client.get("/api/v1/me/followers").status_code == 401
    assert api_client.get("/api/v1/me/following", **guest_headers()).status_code == 401
    assert api_client.get("/api/v1/me/followers", **guest_headers()).status_code == 401

    # Self follow (case-insensitive) -> 400
    res_self = api_client.post(
        "/api/v1/researchers/followa/follow",
        **auth_headers(alice),
    )
    assert res_self.status_code == 400
    assert res_self.json()["error"]["code"] == "VALIDATION_FAILED"

    # Missing / inactive / deleted target -> 404 on POST & DELETE
    for missing_nick in ("no_such_user", inactive.nickname, deleted.nickname):
        assert (
            api_client.post(
                f"/api/v1/researchers/{missing_nick}/follow",
                **auth_headers(alice),
            ).status_code
            == 404
        )
        assert (
            api_client.delete(
                f"/api/v1/researchers/{missing_nick}/follow",
                **auth_headers(alice),
            ).status_code
            == 404
        )

    # Follow Bob: 201 -> 200 idempotent
    f1 = api_client.post("/api/v1/researchers/followb/follow", **auth_headers(alice))
    assert f1.status_code == 201
    assert f1.json()["data"] == {"following": True, "followers_count": 1}

    f2 = api_client.post("/api/v1/researchers/FollowB/follow", **auth_headers(alice))
    assert f2.status_code == 200
    assert f2.json()["data"] == {"following": True, "followers_count": 1}

    # Follow Carol too, plus create direct Follow rows with inactive/deleted users
    assert (
        api_client.post("/api/v1/researchers/FollowC/follow", **auth_headers(alice)).status_code
        == 201
    )
    Follow.objects.create(follower=alice, following=inactive)
    Follow.objects.create(follower=alice, following=deleted)

    Follow.objects.create(follower=bob, following=alice)
    Follow.objects.create(follower=carol, following=alice)
    Follow.objects.create(follower=inactive, following=alice)
    Follow.objects.create(follower=deleted, following=alice)

    # GET /me/following with limit=1 cursor (only Carol & Bob, newest first)
    p1 = api_client.get("/api/v1/me/following?limit=1", **auth_headers(alice))
    assert p1.status_code == 200
    b1 = p1.json()
    assert [r["nickname"] for r in b1["data"]["researchers"]] == ["FollowC"]
    assert "followed_at" in b1["data"]["researchers"][0]
    c1 = b1["meta"]["next_cursor"]
    assert c1 is not None

    p2 = api_client.get(f"/api/v1/me/following?limit=1&cursor={c1}", **auth_headers(alice))
    assert p2.status_code == 200
    assert [r["nickname"] for r in p2.json()["data"]["researchers"]] == ["FollowB"]
    assert p2.json()["meta"]["next_cursor"] is None

    # GET /me/followers (only Carol & Bob, inactive/deleted excluded)
    pf = api_client.get("/api/v1/me/followers", **auth_headers(alice))
    assert pf.status_code == 200
    assert [r["nickname"] for r in pf.json()["data"]["researchers"]] == ["FollowC", "FollowB"]

    # Unfollow Bob twice -> 204 both times
    assert (
        api_client.delete("/api/v1/researchers/FollowB/follow", **auth_headers(alice)).status_code
        == 204
    )
    assert (
        api_client.delete("/api/v1/researchers/FollowB/follow", **auth_headers(alice)).status_code
        == 204
    )
    pf_after = api_client.get("/api/v1/me/following", **auth_headers(alice))
    assert [r["nickname"] for r in pf_after.json()["data"]["researchers"]] == ["FollowC"]
