# main.py
from fastapi import FastAPI, HTTPException, Depends, status
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import List, Optional, Literal

from database import SessionLocal, engine, Base
from models import Categoria, Item, Envio, EnvioItem
from services.ga_solver import GASolver, GAConfig

# Crear tablas si no existen
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Gestión de Envíos (Inventario + GA)",
    version="3.0.0",
    description="CRUD de categorías, items y envíos, con resolución vía Algoritmo Genético."
)

# ───────────────────────── Dependencia DB ─────────────────────────
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ───────────────────────── Schemas Pydantic ─────────────────────────
# Categorías
class CategoriaCreate(BaseModel):
    nombre: str = Field(..., min_length=1)
    descripcion: Optional[str] = None

class CategoriaRead(BaseModel):
    id: int
    nombre: str
    descripcion: Optional[str] = None
    class Config: orm_mode = True

# Items
class ItemBase(BaseModel):
    ganancia: float = Field(..., ge=0)
    peso: float = Field(..., gt=0)
    categoria_ids: List[int] = Field(default_factory=list, description="IDs de categorías")

class ItemCreate(ItemBase):
    pass

class ItemRead(BaseModel):
    id: int
    ganancia: float
    peso: float
    categorias: List[CategoriaRead]
    class Config: orm_mode = True

# Envíos
class EnvioCreate(BaseModel):
    destino: str = Field(..., min_length=1)
    limite_vehiculo: float = Field(..., gt=0)
    candidatos: Optional[List[int]] = Field(
        default=None,
        description="IDs de items candidatos (opcional; si se omite, usa todo el inventario)"
    )

class EnvioItemRead(BaseModel):
    id: int
    item_id: int
    seleccionado: bool
    ganancia: float
    peso: float
    class Config: orm_mode = True

class EnvioRead(BaseModel):
    id: int
    destino: str
    limite_vehiculo: float
    ganancia_total: Optional[float] = None
    peso_total: Optional[float] = None
    items: List[EnvioItemRead] = []
    class Config: orm_mode = True

# GA: Request/Response
class GARequest(BaseModel):
    porcentajeCruza: float = Field(0.8, gt=0, le=1)
    porcentajeMutacion: float = Field(0.02, ge=0, le=1)
    metodoSeleccion: Literal["tournament", "roulette", "rank"] = "tournament"
    metodoCruza: Literal["one_point", "two_point", "uniform"] = "one_point"
    tamanoPoblacion: int = Field(60, ge=10)
    generaciones: int = Field(120, ge=10)
    elitismo: int = Field(2, ge=0)
    seed: Optional[int] = None
    limiteVehiculo: Optional[float] = Field(None, gt=0)

class GAResponse(BaseModel):
    envio_id: int
    item_ids_seleccionados: List[int]
    peso_total: float
    ganancia_total: float
    generacion_final: int
    fitness_mejor: float

# ───────────────────────── Endpoints ─────────────────────────
@app.get("/health")
def health():
    return {"status": "ok"}

# ---- Categorías ----
@app.post("/categorias", response_model=CategoriaRead, status_code=status.HTTP_201_CREATED)
def crear_categoria(payload: CategoriaCreate, db: Session = Depends(get_db)):
    existe = db.query(Categoria).filter(Categoria.nombre == payload.nombre).first()
    if existe:
        raise HTTPException(409, "La categoría ya existe")
    obj = Categoria(nombre=payload.nombre, descripcion=payload.descripcion)
    db.add(obj); db.commit(); db.refresh(obj)
    return obj

@app.get("/categorias", response_model=List[CategoriaRead])
def listar_categorias(db: Session = Depends(get_db)):
    return db.query(Categoria).all()

# ---- Items ----
@app.post("/items", response_model=ItemRead, status_code=status.HTTP_201_CREATED)
def crear_item(payload: ItemCreate, db: Session = Depends(get_db)):
    cats = []
    if payload.categoria_ids:
        cats = db.query(Categoria).filter(Categoria.id.in_(payload.categoria_ids)).all()
        if len(cats) != len(set(payload.categoria_ids)):
            raise HTTPException(400, "Alguna categoría no existe")
    obj = Item(ganancia=payload.ganancia, peso=payload.peso, categorias=cats)
    db.add(obj); db.commit(); db.refresh(obj)
    return obj

@app.get("/items", response_model=List[ItemRead])
def listar_items(db: Session = Depends(get_db)):
    return db.query(Item).all()

# ---- Envíos ----
@app.post("/envios", response_model=EnvioRead, status_code=status.HTTP_201_CREATED)
def crear_envio(payload: EnvioCreate, db: Session = Depends(get_db)):
    envio = Envio(destino=payload.destino, limite_vehiculo=payload.limite_vehiculo)
    db.add(envio); db.commit(); db.refresh(envio)

    # Si mandan candidatos, se registran en EnvioItem como "no seleccionados" (snapshot)
    if payload.candidatos:
        items = db.query(Item).filter(Item.id.in_(payload.candidatos)).all()
        if len(items) != len(set(payload.candidatos)):
            raise HTTPException(400, "Algún item candidato no existe")
        for it in items:
            db.add(EnvioItem(
                envio_id=envio.id,
                item_id=it.id,
                seleccionado=False,
                ganancia=it.ganancia,
                peso=it.peso
            ))
        db.commit()
    db.refresh(envio)
    return envio

@app.get("/envios", response_model=List[EnvioRead])
def listar_envios(db: Session = Depends(get_db)):
    return db.query(Envio).all()

@app.get("/envios/{envio_id}", response_model=EnvioRead)
def obtener_envio(envio_id: int, db: Session = Depends(get_db)):
    obj = db.query(Envio).filter(Envio.id == envio_id).first()
    if not obj:
        raise HTTPException(404, "Envio no encontrado")
    return obj

# ---- Resolver con Algoritmo Genético ----
@app.post("/envios/{envio_id}/resolver", response_model=GAResponse)
def resolver_envio_ga(envio_id: int, params: GARequest, db: Session = Depends(get_db)):
    envio = db.query(Envio).filter(Envio.id == envio_id).first()
    if not envio:
        raise HTTPException(404, "Envio no encontrado")

    capacidad = params.limiteVehiculo if params.limiteVehiculo is not None else envio.limite_vehiculo

    # 1) Candidatos: usar los que ya estén vinculados; si no hay, usar todo el inventario
    env_items = db.query(EnvioItem).filter(EnvioItem.envio_id == envio_id).all()
    if env_items:
        candidatos = []
        for ei in env_items:
            it = db.query(Item).filter(Item.id == ei.item_id).first()
            if it:
                candidatos.append((it.id, it.peso, it.ganancia))
    else:
        items = db.query(Item).all()
        if not items:
            raise HTTPException(400, "No hay items en inventario para resolver")
        candidatos = [(it.id, it.peso, it.ganancia) for it in items]
        # Registrar como candidatos no seleccionados (snapshot)
        for it in items:
            db.add(EnvioItem(
                envio_id=envio.id,
                item_id=it.id,
                seleccionado=False,
                ganancia=it.ganancia,
                peso=it.peso
            ))
        db.commit()

    # 2) Ejecutar GA
    cfg = GAConfig(
        tamano_poblacion=params.tamanoPoblacion,
        generaciones=params.generaciones,
        porcentaje_cruza=params.porcentajeCruza,
        porcentaje_mutacion=params.porcentajeMutacion,
        metodo_seleccion=params.metodoSeleccion,
        metodo_cruza=params.metodoCruza,
        elitismo=params.elitismo,
        seed=params.seed,
    )
    solver = GASolver(items=candidatos, capacidad=capacidad, cfg=cfg)
    res = solver.run()
    seleccion_ids = set(res["seleccion_item_ids"])

    # 3) Persistir: marcar seleccionados en EnvioItem y guardar totales en Envio
    env_items = db.query(EnvioItem).filter(EnvioItem.envio_id == envio_id).all()
    mapa = {ei.item_id: ei for ei in env_items}
    # Asegurar que todos los candidatos existen en EnvioItem
    for item_id, peso, ganancia in candidatos:
        if item_id not in mapa:
            ei = EnvioItem(
                envio_id=envio.id,
                item_id=item_id,
                seleccionado=False,
                ganancia=ganancia,
                peso=peso
            )
            db.add(ei); mapa[item_id] = ei
    db.commit()

    for item_id, ei in mapa.items():
        ei.seleccionado = (item_id in seleccion_ids)
    db.commit()

    envio.peso_total = float(res["peso_total"])
    envio.ganancia_total = float(res["ganancia_total"])
    db.commit(); db.refresh(envio)

    return GAResponse(
        envio_id=envio.id,
        item_ids_seleccionados=sorted(list(seleccion_ids)),
        peso_total=float(res["peso_total"]),
        ganancia_total=float(res["ganancia_total"]),
        generacion_final=int(res["generacion_final"]),
        fitness_mejor=float(res["fitness_mejor"]),
    )
