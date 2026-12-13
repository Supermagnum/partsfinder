"""Aggregate part search across enabled sources."""

from __future__ import annotations

from partsfinder.cache import ResponseCache
from partsfinder.config import ApiConfig, load_config
from partsfinder.models import (
    CapacitorQuery,
    DiodeQuery,
    InductorQuery,
    LedQuery,
    PartMatch,
    ResistorQuery,
)
from partsfinder.ranking import (
    filter_capacitors,
    filter_diodes,
    filter_inductors,
    filter_leds,
    filter_resistors,
    mark_rf_flags,
    rank_parts,
)
from partsfinder.sources.digikey import DigiKeyClient
from partsfinder.sources.jlcsearch import JlcSearchClient
from partsfinder.sources.mouser import MouserClient


class PartSearch:
    def __init__(
        self,
        config: ApiConfig | None = None,
        *,
        jlc: JlcSearchClient | None = None,
        digikey: DigiKeyClient | None = None,
        mouser: MouserClient | None = None,
    ) -> None:
        self.config = config or load_config()
        cache = ResponseCache(self.config.cache_dir)
        self.jlc = jlc or JlcSearchClient(cache=cache)
        self.digikey = digikey or DigiKeyClient(
            self.config.digikey_client_id,
            self.config.digikey_client_secret,
            sandbox=self.config.digikey_sandbox,
            cache=cache,
        )
        self.mouser = mouser or MouserClient(self.config.mouser_api_key, cache=cache)

    def search_capacitors(self, query: CapacitorQuery) -> list[PartMatch]:
        parts: list[PartMatch] = []
        parts.extend(self.jlc.search_capacitors(query))
        parts.extend(self.digikey.search_capacitors(query))
        parts.extend(self.mouser.search_capacitors(query))
        mark_rf_flags(parts)
        filtered = filter_capacitors(parts, query)
        return rank_parts(filtered, package_min=query.package_min, rf_high_q=query.rf_high_q)

    def search_resistors(self, query: ResistorQuery) -> list[PartMatch]:
        parts: list[PartMatch] = []
        parts.extend(self.jlc.search_resistors(query))
        parts.extend(self.digikey.search_resistors(query))
        parts.extend(self.mouser.search_resistors(query))
        filtered = filter_resistors(parts, query)
        return rank_parts(filtered, package_min=query.package_min, rf_high_q=query.thin_film)

    def search_inductors(self, query: InductorQuery) -> list[PartMatch]:
        parts: list[PartMatch] = []
        parts.extend(self.jlc.search_inductors(query))
        parts.extend(self.digikey.search_inductors(query))
        parts.extend(self.mouser.search_inductors(query))
        filtered = filter_inductors(parts, query)
        return rank_parts(filtered, package_min=query.package_min, rf_high_q=False)

    def search_diodes(self, query: DiodeQuery) -> list[PartMatch]:
        parts: list[PartMatch] = []
        parts.extend(self.jlc.search_diodes(query))
        parts.extend(self.digikey.search_diodes(query))
        parts.extend(self.mouser.search_diodes(query))
        filtered = filter_diodes(parts, query)
        return rank_parts(filtered, package_min=query.package, rf_high_q=False)

    def search_leds(self, query: LedQuery) -> list[PartMatch]:
        parts: list[PartMatch] = []
        parts.extend(self.jlc.search_leds(query))
        parts.extend(self.digikey.search_leds(query))
        parts.extend(self.mouser.search_leds(query))
        filtered = filter_leds(parts, query)
        return rank_parts(filtered, package_min=query.package_min, rf_high_q=False)
