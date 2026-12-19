"""Base de conocimiento por dominio: la búsqueda híbrida del M2, filtrada por documento."""

import threading

from src import trazas
from src.config import get_settings
from src.embeddings import EmbeddingUnavailableError, get_embedder
from src.errores import ErrorDeEntrada, ErrorDelSistema
from src.hybrid import HybridRetriever

MAX_CONSULTA = 500


class Conocimiento:
    """Un buscador por documento. El filtro va antes del top-k, dentro de cada búsqueda."""

    def __init__(self, embedder=None, persist_dir=None):
        self.cfg = get_settings()
        self._embedder = embedder
        self._dir = persist_dir or self.cfg.chroma_dir
        self._buscadores: dict[str | None, HybridRetriever] = {}
        self._cerrojo = threading.Lock()

    def _buscador(self, fuente: str | None) -> HybridRetriever:
        with self._cerrojo:  # los especialistas corren en paralelo y comparten esta instancia
            if fuente not in self._buscadores:
                self._embedder = self._embedder or get_embedder()
                self._buscadores[fuente] = HybridRetriever(self._dir, self.cfg.strategy, self._embedder, source=fuente)
            return self._buscadores[fuente]

    def buscar(self, consulta: str, fuente: str | None = None) -> dict:
        """Los fragmentos más relevantes de `fuente` (None: todo el corpus)."""
        if not isinstance(consulta, str) or not consulta.strip():
            raise ErrorDeEntrada("consulta tiene que ser un texto no vacío")
        with trazas.observar("retrieval", "retriever", entrada={"consulta": consulta, "fuente": fuente}) as o:
            try:
                chunks = self._buscador(fuente).search(consulta[:MAX_CONSULTA], self.cfg.top_k)
            except EmbeddingUnavailableError as e:
                raise ErrorDelSistema(str(e)) from e  # ya se reintentó adentro
            o.salida = [c.chunk_id for c in chunks]
        return {"fragmentos": [{"id": c.chunk_id, "texto": c.content} for c in chunks],
                "recordatorio": "Terminá la respuesta con los ids de los fragmentos que usaste, entre corchetes."}
