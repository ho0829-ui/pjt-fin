from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from campus_common.models.base import Base, BigIntPKMixin, TimestampMixin


class Concept(BigIntPKMixin, TimestampMixin, Base):
    __tablename__ = "concepts"

    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    building_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("buildings.id"), nullable=False)


class ConceptPrerequisite(TimestampMixin, Base):
    __tablename__ = "concept_prerequisites"

    concept_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("concepts.id"),
        primary_key=True,
    )
    prerequisite_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("concepts.id"),
        primary_key=True,
    )


class ExperimentConcept(TimestampMixin, Base):
    __tablename__ = "experiment_concepts"

    experiment_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("experiments.id"),
        primary_key=True,
    )
    concept_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("concepts.id"),
        primary_key=True,
    )
