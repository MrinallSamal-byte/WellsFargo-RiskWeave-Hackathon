"""Fixed-corpus TF-IDF + lexicon SemanticMatcher (PLAN.md §11.5, AGENTS.md §4–5)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import numpy as np
import yaml

from riskweave.models.common import EntityType
from riskweave.models.records import Entity
from riskweave.semantic.embedder import TfidfEmbedder
from riskweave.semantic.lexicon import compile_lexicon, expand_lexicon, load_lexicon


class SemanticMatcher:
    """Deterministic semantic matcher fitted once at startup on taxonomy, controls, and fixed corpus."""

    def __init__(
        self,
        *,
        config_dir: str | Path = "code/config",
        reference_entities: Sequence[Entity] = (),
        rules: dict[str, Any] | None = None,
    ) -> None:
        cfg_path = Path(config_dir)
        self.lexicon = load_lexicon(cfg_path)
        self._compiled_lexicon = compile_lexicon(self.lexicon)
        self._expand_cache: dict[str, str] = {}
        rules_cfg = rules or {}
        links_cfg = rules_cfg.get("links", {})
        self.floor = float(links_cfg.get("semantic_floor", 0.18))
        self.span = float(links_cfg.get("semantic_span", 0.32))
        self.scale = float(links_cfg.get("semantic_scale", 0.85))
        word_w = float(links_cfg.get("word_weight", 0.60))
        char_w = float(links_cfg.get("char_weight", 0.40))

        self.embedder = TfidfEmbedder(word_weight=word_w, char_weight=char_w)

        tax_file = cfg_path / "taxonomy.yaml"
        tax_data = yaml.safe_load(tax_file.read_text(encoding="utf-8")) if tax_file.exists() else {}
        corpus_file = cfg_path / "semantic_corpus.txt"
        corpus_lines = (
            [ln.strip() for ln in corpus_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            if corpus_file.exists()
            else []
        )

        # Build rich FailureMode profiles from taxonomy.yaml + reference controls mitigating each FM
        ctrl_names_by_fm: dict[str, list[str]] = {}
        ctrl_texts: list[str] = []
        for ent in reference_entities:
            if ent.entity_type == EntityType.CONTROL:
                ctrl_texts.append(ent.name)
                for target in ent.attributes.get("mitigates", []):
                    ctrl_names_by_fm.setdefault(target, []).append(ent.name)

        self.fm_profiles: dict[str, str] = {}
        for fm in tax_data.get("failure_modes", []):
            fid = str(fm["id"])
            parts = [
                str(fm.get("name", "")),
                str(fm.get("description", "")),
                " ".join(str(k) for k in fm.get("keywords", [])),
                " ".join(ctrl_names_by_fm.get(fid, [])),
            ]
            self.fm_profiles[fid] = expand_lexicon(" ".join(parts), self.lexicon)

        # Supplement from reference FailureMode entities if taxonomy didn't list them
        for ent in reference_entities:
            if ent.entity_type == EntityType.FAILURE_MODE and ent.entity_id not in self.fm_profiles:
                parts = [
                    ent.name,
                    str(ent.attributes.get("description", "")),
                    " ".join(str(k) for k in ent.attributes.get("keywords", [])),
                    " ".join(ctrl_names_by_fm.get(ent.entity_id, [])),
                ]
                self.fm_profiles[ent.entity_id] = expand_lexicon(" ".join(parts), self.lexicon)

        fixed_docs: list[str] = []
        fixed_docs.extend(self.fm_profiles.values())
        for t in tax_data.get("risk_themes", []):
            fixed_docs.append(expand_lexicon(f"{t.get('name', '')} {t.get('description', '')}", self.lexicon))
        for ct in ctrl_texts:
            fixed_docs.append(expand_lexicon(ct, self.lexicon))
        for exp in self.lexicon.values():
            fixed_docs.append(expand_lexicon(exp, self.lexicon))
        for line in corpus_lines:
            fixed_docs.append(expand_lexicon(line, self.lexicon))

        self.embedder.fit(fixed_docs)
        self._fm_ids = sorted(self.fm_profiles.keys())
        if self._fm_ids:
            fm_texts = [self.fm_profiles[fid] for fid in self._fm_ids]
            self._fm_word, self._fm_char = self.embedder.embed_split(fm_texts)
        else:
            self._fm_word = np.zeros((0, 0))
            self._fm_char = np.zeros((0, 0))

        self._word_vocab = self.embedder.word_vec.get_feature_names_out()
        self._vec_cache: dict[str, tuple[np.ndarray, np.ndarray]] = {}

    def _embed_one(self, expanded_text: str) -> tuple[np.ndarray, np.ndarray]:
        cached = self._vec_cache.get(expanded_text)
        if cached is not None:
            return cached
        w_mat, c_mat = self.embedder.embed_split([expanded_text])
        pair = (w_mat[0], c_mat[0])
        if len(self._vec_cache) < 8192:
            self._vec_cache[expanded_text] = pair
        return pair

    def _expand(self, text: str) -> str:
        cached = self._expand_cache.get(text)
        if cached is not None:
            return cached
        exp = expand_lexicon(text, self.lexicon, self._compiled_lexicon)
        if len(self._expand_cache) < 8192:
            self._expand_cache[text] = exp
        return exp

    def _raw_sim_all(self, text: str) -> tuple[np.ndarray, np.ndarray]:
        exp = self._expand(text)
        if not exp or not self._fm_ids:
            return np.zeros(len(self._fm_ids)), np.zeros((0,))
        w_vec, c_vec = self._embed_one(exp)
        w_sim = self._fm_word @ w_vec
        c_sim = self._fm_char @ c_vec
        comb = self.embedder.word_weight * w_sim + self.embedder.char_weight * c_sim
        return comb, w_vec

    def _matched_terms(self, w_vec: np.ndarray, fm_idx: int, limit: int = 5) -> list[str]:
        if w_vec.size == 0 or self._fm_word.size == 0:
            return []
        overlap = w_vec * self._fm_word[fm_idx]
        nz = np.where(overlap > 0.0)[0]
        if nz.size == 0:
            return []
        top_idx = nz[np.argsort(-overlap[nz])[:limit]]
        return [str(self._word_vocab[i]) for i in top_idx]

    def raw_similarity(self, text: str, fm_id: str) -> tuple[float, list[str]]:
        if fm_id not in self._fm_ids:
            return 0.0, []
        sims, w_vec = self._raw_sim_all(text)
        idx = self._fm_ids.index(fm_id)
        return float(sims[idx]), self._matched_terms(w_vec, idx)

    def calibrate(self, raw_sim: float) -> float:
        if raw_sim < self.floor:
            return 0.0
        return float(np.clip((raw_sim - self.floor) / max(self.span, 1e-6), 0.0, 1.0) * self.scale)

    def score(self, text: str, fm_id: str) -> float:
        """Return calibrated semantic confidence in [0, scale] for text vs fm_id."""
        raw, _ = self.raw_similarity(text, fm_id)
        return self.calibrate(raw)

    def score_with_terms(self, text: str, fm_id: str) -> tuple[float, float, list[str]]:
        """Return (calibrated_conf, raw_sim, matched_terms)."""
        raw, terms = self.raw_similarity(text, fm_id)
        return self.calibrate(raw), raw, terms

    def top_fms(self, text: str, k: int = 3) -> list[tuple[str, float, list[str]]]:
        """Return top-k failure modes ranked by calibrated semantic score."""
        if not self._fm_ids:
            return []
        sims, w_vec = self._raw_sim_all(text)
        order = np.argsort(-sims)
        out: list[tuple[str, float, list[str]]] = []
        for idx in order[:k]:
            fid = self._fm_ids[int(idx)]
            cal = self.calibrate(float(sims[int(idx)]))
            terms = self._matched_terms(w_vec, int(idx))
            out.append((fid, round(cal, 4), terms))
        return out

    def all_fm_matches(self, text: str) -> list[tuple[str, float, float, list[str]]]:
        """Return all FMs with calibrated confidence > 0 as (fm_id, conf, raw_sim, matched_terms)."""
        if not self._fm_ids:
            return []
        sims, w_vec = self._raw_sim_all(text)
        out: list[tuple[str, float, float, list[str]]] = []
        for idx, fid in enumerate(self._fm_ids):
            raw = float(sims[idx])
            cal = self.calibrate(raw)
            if cal > 0.0:
                out.append((fid, round(cal, 4), round(raw, 4), self._matched_terms(w_vec, idx)))
        out.sort(key=lambda item: (-item[1], item[0]))
        return out

    def similarity(self, text_a: str, text_b: str) -> float:
        """Compute cosine similarity between two arbitrary texts using the fixed embedder."""
        exp_a = self._expand(text_a)
        exp_b = self._expand(text_b)
        if not exp_a or not exp_b:
            return 0.0
        wa, ca = self._embed_one(exp_a)
        wb, cb = self._embed_one(exp_b)
        w_sim = float(np.dot(wa, wb))
        c_sim = float(np.dot(ca, cb))
        return float(self.embedder.word_weight * w_sim + self.embedder.char_weight * c_sim)

    def pairwise_similarity_matrix(self, texts: Sequence[str]) -> np.ndarray:
        """Compute full NxN cosine similarity matrix in one vectorized BLAS pass."""
        n = len(texts)
        if n == 0:
            return np.zeros((0, 0), dtype=float)
        ws = []
        cs = []
        for t in texts:
            exp = self._expand(t)
            w_v, c_v = self._embed_one(exp)
            ws.append(w_v)
            cs.append(c_v)
        w_mat = np.vstack(ws)
        c_mat = np.vstack(cs)
        return self.embedder.word_weight * (w_mat @ w_mat.T) + self.embedder.char_weight * (c_mat @ c_mat.T)

    def top_terms(self, texts: Sequence[str], k: int = 8) -> list[str]:
        """Extract top-k distinctive unigram/bigram terms across a cluster of texts."""
        expanded = [expand_lexicon(t, self.lexicon) for t in texts if t.strip()]
        if not expanded:
            return []
        w_mat, _ = self.embedder.embed_split(expanded)
        mean_weights = np.mean(w_mat, axis=0)
        nz = np.where(mean_weights > 0.0)[0]
        if nz.size == 0:
            return []
        order = nz[np.argsort(-mean_weights[nz])]
        selected: list[str] = []
        for idx in order:
            term = str(self._word_vocab[int(idx)])
            if len(term) < 3 or term.isdigit():
                continue
            selected.append(term)
            if len(selected) >= k:
                break
        return selected
