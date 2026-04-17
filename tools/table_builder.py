"""Build structured fact tables for rich reports."""

from __future__ import annotations

from tools.report_models import FactTable, StatisticsBlock


class TableBuilder:
    """Create stable tables from structured research data."""

    def key_facts(
        self,
        topic: str,
        report_type: str,
        stats: list[StatisticsBlock],
        confidence_note: str = "",
    ) -> FactTable:
        rows = [
            ["Topic", topic],
            ["Report type", report_type.replace("_", " ")],
            ["Research mode", "Local-first analyst draft"],
            [
                "Confidence note",
                confidence_note
                or "Quantitative claims are limited to locally seeded data until live sources are connected.",
            ],
        ]
        for stat in stats[:5]:
            value = f"{stat.value} {stat.unit}".strip()
            rows.append([stat.label, value])
        return FactTable("Key Facts", ["Fact", "Value"], rows)

    def specifications(self, topic: str) -> FactTable | None:
        normalized = topic.lower()
        if "porsche" in normalized and "911" in normalized and "gt3" in normalized:
            return FactTable(
                "Performance / Specifications",
                ["Specification", "Value", "Analyst note"],
                [
                    ["Engine", "4.0L naturally aspirated flat-six", "Defines the emotional and motorsport character."],
                    ["Power", "518 hp", "Strong output, but not the only performance story."],
                    ["Transmission", "7-speed PDK", "Optimized for fast, repeatable lap performance."],
                    ["0-60 mph", "Approximately 3.0 seconds", "Straight-line speed is secondary to track consistency."],
                    ["Top speed", "Approximately 184 mph", "Lower than some rivals because aero and gearing are track-biased."],
                    ["Primary focus", "Track performance and aerodynamic downforce", "The RS brief prioritizes precision, grip, and endurance."],
                ],
            )
        return None

    def analyst_matrix(self, topic: str, report_type: str) -> FactTable:
        if report_type == "car_report":
            return FactTable(
                "Analyst View",
                ["Dimension", "Readout", "Why it matters"],
                [
                    ["Positioning", "Track-focused flagship variant", "Clarifies why comfort and top speed are not the main evaluation criteria."],
                    ["Core appeal", "Naturally aspirated response plus extreme aero", "Separates it from turbocharged, luxury, or grand-touring alternatives."],
                    ["Buyer lens", "Enthusiast, collector, track-day driver", "Explains why usability tradeoffs can be acceptable."],
                    ["Main tradeoff", "Road comfort versus circuit capability", "Frames the car as a specialized tool rather than a universal sports car."],
                ],
            )
        return FactTable(
            "Analyst View",
            ["Dimension", "Readout", "Why it matters"],
            [
                ["Strategic role", "Core subject of the report", "Helps organize the research around decisions and implications."],
                ["Information quality", "Local-first draft", "Signals where future verified sources should be added."],
                ["Next research step", "Add live citations and current data", "Improves confidence before publishing externally."],
            ],
        )
