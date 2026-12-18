from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction

from apps.campus.models import Building, BuildingKind, BuildingStatus


@pytest.mark.django_db
def test_building_natural_key_roundtrip_and_timestamps() -> None:
    building = Building.objects.create(
        slug="os",
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-1",
        theme="engine_room",
        color="#F28C38",
        sort_order=1,
    )

    assert building.natural_key() == ("os",)
    fetched = Building.objects.get_by_natural_key(*building.natural_key())
    assert fetched.pk == building.pk
    assert fetched.created_at is not None
    assert fetched.updated_at is not None
    assert fetched.module_key is None


@pytest.mark.django_db
def test_building_unique_slug_raises_integrity_error() -> None:
    Building.objects.create(
        slug="network",
        kind=BuildingKind.LAB,
        name="네트워크 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-2",
        theme="harbor_post_office",
        color="#3B8BEB",
        sort_order=2,
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        Building.objects.create(
            slug="network",
            kind=BuildingKind.FACILITY,
            name="중복",
            status=BuildingStatus.OPEN,
            map_slot="facility-9",
            color="#000000",
            sort_order=99,
        )
