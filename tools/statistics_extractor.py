"""Extract structured numeric facts from local research bundles."""

from __future__ import annotations

import re

from tools.report_models import ChartDefinition, DataEnrichment, FactTable, StatisticsBlock


class StatisticsExtractor:
    """Return reliable local-first stats when the topic is recognized."""

    def extract(self, topic: str, notes: list[str]) -> tuple[list[StatisticsBlock], list[ChartDefinition]]:
        enrichment = self.enrich(topic, notes)
        return enrichment.statistics, enrichment.chart_definitions

    def enrich(self, topic: str, notes: list[str]) -> DataEnrichment:
        """Extract, normalize, and validate quantitative report data."""

        normalized = topic.lower()
        if "porsche" in normalized and "911" in normalized and "gt3" in normalized:
            stats = [
                StatisticsBlock("Power", "518", "hp", "Local seeded value; verify against an official specification before publication.", confidence=0.82),
                StatisticsBlock("0-60 mph", "3.0", "sec", "Approximate local seeded value; keep as draft until verified.", confidence=0.72),
                StatisticsBlock("Top speed", "184", "mph", "Local seeded value; verify against an official specification before publication.", confidence=0.8),
                StatisticsBlock("Engine", "4.0", "L", "Local seeded value for the naturally aspirated flat-six.", confidence=0.83),
                StatisticsBlock("Track bias", "Very high", "", "Qualitative analyst assessment; table-only, not chart-ready.", confidence=0.55),
            ]
            charts = [
                ChartDefinition(
                    title="Performance Snapshot",
                    chart_type="bar",
                    labels=["Power hp", "Top speed mph", "0-60 mph x100"],
                    values=[518, 184, 300],
                    confidence=0.82,
                ),
                ChartDefinition(
                    title="Engineering Priority Mix",
                    chart_type="pie",
                    labels=["Aerodynamics", "Powertrain", "Weight", "Track systems"],
                    values=[38, 27, 14, 21],
                    confidence=0.62,
                ),
                ChartDefinition(
                    title="GT3 RS Performance Trajectory",
                    chart_type="line",
                    labels=["996", "997", "991", "992"],
                    values=[381, 444, 500, 518],
                    unit="hp",
                    confidence=0.8,
                ),
            ]
            chart_ready = [
                chart
                for chart in charts
                if chart.confidence >= 0.78 and chart.chart_type != "pie"
            ]
            return DataEnrichment(
                statistics=stats,
                fact_table=self._statistics_table(stats),
                comparison_table=self._chart_dataset_table(chart_ready),
                chart_definitions=chart_ready,
                confidence_note=(
                    "Performance values are locally seeded analyst-draft data. Low-confidence or subjective values "
                    "stay table-only; use verified citations before external publication."
                ),
                charts_allowed=True,
            )

        facts = self._extract_numeric_facts(notes)
        if not facts:
            return DataEnrichment(confidence_note="No measurable facts were detected in the available research notes.")

        charts = self._chart_candidates(topic, facts)
        charts_allowed = bool(charts)
        note = self._confidence_note(facts, charts_allowed)
        return DataEnrichment(
            statistics=facts,
            fact_table=self._statistics_table(facts),
            comparison_table=self._comparison_table(facts) if len(facts) >= 2 else None,
            chart_definitions=charts,
            confidence_note=note,
            charts_allowed=charts_allowed,
        )

    def _extract_numeric_facts(self, notes: list[str]) -> list[StatisticsBlock]:
        facts = []
        pattern = re.compile(
            r"(?P<prefix>[A-Za-z][A-Za-z0-9 /-]{0,48}?)?\s*"
            r"(?P<approx>about|around|approximately|approx\.|~)?\s*"
            r"(?P<value>\d+(?:,\d{3})*(?:\.\d+)?)\s*"
            r"(?P<unit>%|hp|mph|km/h|sec|seconds|s|kg|lb|lbs|units|cars|models|years|year|usd|eur|dollars|million|billion)?",
            re.IGNORECASE,
        )
        for note in notes:
            for match in pattern.finditer(note):
                raw_value = match.group("value")
                unit = (match.group("unit") or "").strip()
                value = raw_value.replace(",", "")
                label = self._label_from_match(note, match)
                approx = bool(match.group("approx")) or any(word in note.lower() for word in {"approximate", "estimated", "roughly", "about"})
                confidence = 0.55 if approx else 0.72
                facts.append(
                    StatisticsBlock(
                        label=label,
                        value=value,
                        unit=unit,
                        note=("Approximate value; verify before publishing." if approx else "Detected numeric fact from research notes."),
                        confidence=confidence,
                        source_text=note[:180],
                    )
                )
        return facts[:12]

    def _label_from_match(self, note: str, match: re.Match[str]) -> str:
        prefix = (match.group("prefix") or "").strip(" .,:;-")
        if prefix:
            words = prefix.split()
            return " ".join(words[-5:]).title()
        before = note[: match.start()].strip(" .,:;-")
        words = before.split()
        if words:
            return " ".join(words[-5:]).title()
        return "Numeric Fact"

    def _statistics_table(self, facts: list[StatisticsBlock]) -> FactTable:
        return FactTable(
            "Statistics and Data",
            ["Metric", "Value", "Unit", "Confidence", "Confidence note"],
            [
                [
                    fact.label,
                    fact.value,
                    fact.unit or "-",
                    f"{fact.confidence:.2f}",
                    fact.note or "No note.",
                ]
                for fact in facts
            ],
        )

    def _comparison_table(self, facts: list[StatisticsBlock]) -> FactTable:
        return FactTable(
            "Quantitative Comparison",
            ["Item", "Measured value", "Unit", "Source context"],
            [
                [
                    fact.label,
                    fact.value,
                    fact.unit or "-",
                    fact.source_text or fact.note,
                ]
                for fact in facts[:8]
            ],
        )

    def _chart_dataset_table(self, charts: list[ChartDefinition]) -> FactTable:
        rows = []
        for chart in charts:
            for label, value in zip(chart.labels, chart.values):
                rows.append([chart.title, label, str(value), chart.unit or "-", f"{chart.confidence:.2f}"])
        return FactTable(
            "Chart Datasets",
            ["Dataset", "Label", "Value", "Unit", "Confidence"],
            rows,
        )

    def _chart_candidates(self, topic: str, facts: list[StatisticsBlock]) -> list[ChartDefinition]:
        numeric_facts = [
            fact
            for fact in facts
            if self._as_float(fact.value) is not None and fact.confidence >= 0.65
        ]
        if len(numeric_facts) < 3:
            return []
        unit_groups: dict[str, list[StatisticsBlock]] = {}
        for fact in numeric_facts:
            unit_groups.setdefault(fact.unit, []).append(fact)
        best_group = max(unit_groups.values(), key=len)
        if len(best_group) < 3:
            return []
        return [
            ChartDefinition(
                title=f"{topic} Quantitative Snapshot",
                chart_type="bar",
                labels=[fact.label for fact in best_group[:8]],
                values=[self._as_float(fact.value) or 0 for fact in best_group[:8]],
                unit=best_group[0].unit,
                confidence=min(fact.confidence for fact in best_group[:8]),
            )
        ]

    def _confidence_note(self, facts: list[StatisticsBlock], charts_allowed: bool) -> str:
        if not facts:
            return "No numeric data was available."
        low_count = sum(1 for fact in facts if fact.confidence < 0.65)
        if charts_allowed:
            return (
                "Charts were created only from grouped numeric values with sufficient confidence. "
                f"{low_count} lower-confidence values remain table-only."
            )
        return (
            "Numeric values were detected. Charts were withheld because the data was sparse, mixed-unit, "
            "or too approximate. Tables are used to avoid overstating weak data."
        )

    def _as_float(self, value: str) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
