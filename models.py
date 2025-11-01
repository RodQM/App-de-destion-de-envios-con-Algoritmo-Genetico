# models.py
from sqlalchemy import (
    Column, Integer, Float, String, Boolean, DateTime, ForeignKey, Table, CheckConstraint, func
)
from sqlalchemy.orm import relationship, Mapped, mapped_column
from database import Base

# ─────────────────────────────────────────────────────────
# Asociación m:n Item ↔ Categoria
# ─────────────────────────────────────────────────────────
item_categories = Table(
    "item_categories",
    Base.metadata,
    Column("item_id", ForeignKey("items.id", ondelete="CASCADE"), primary_key=True),
    Column("categoria_id", ForeignKey("categorias.id", ondelete="CASCADE"), primary_key=True),
)

class Categoria(Base):
    __tablename__ = "categorias"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    nombre: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(String, nullable=True)

    items: Mapped[list["Item"]] = relationship(
        back_populates="categorias",
        secondary=item_categories,
        lazy="joined"
    )

class Item(Base):
    __tablename__ = "items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ganancia: Mapped[float] = mapped_column(Float, nullable=False)
    peso: Mapped[float] = mapped_column(Float, nullable=False)

    __table_args__ = (
        CheckConstraint("ganancia >= 0", name="chk_item_ganancia_pos"),
        CheckConstraint("peso > 0", name="chk_item_peso_pos"),
    )

    categorias: Mapped[list[Categoria]] = relationship(
        back_populates="items",
        secondary=item_categories,
        lazy="joined"
    )

# ─────────────────────────────────────────────────────────
# Envío y su detalle (relación n:m Envio ↔ Item)
# ─────────────────────────────────────────────────────────
class Envio(Base):
    __tablename__ = "envios"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    destino: Mapped[str] = mapped_column(String, nullable=False)
    limite_vehiculo: Mapped[float] = mapped_column(Float, nullable=False)
    # métricas llenadas al resolver
    ganancia_total: Mapped[float] = mapped_column(Float, nullable=True)
    peso_total: Mapped[float] = mapped_column(Float, nullable=True)
    creado_en: Mapped[str] = mapped_column(DateTime(timezone=True), server_default=func.now())

    items: Mapped[list["EnvioItem"]] = relationship(
        back_populates="envio",
        cascade="all, delete-orphan",
        lazy="joined"
    )

class EnvioItem(Base):
    __tablename__ = "envio_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    envio_id: Mapped[int] = mapped_column(ForeignKey("envios.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), index=True)

    # snapshot de atributos para que los reportes no cambien si el item se edita luego
    seleccionado: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    ganancia: Mapped[float] = mapped_column(Float, nullable=False)
    peso: Mapped[float] = mapped_column(Float, nullable=False)

    envio: Mapped[Envio] = relationship(back_populates="items")
