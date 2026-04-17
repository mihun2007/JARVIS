"""Report template selection and section planning."""

from __future__ import annotations

from tools.report_models import ReportSection


class ReportTemplateLibrary:
    """Create polished section plans for known report types."""

    def detect(self, topic: str) -> str:
        normalized = topic.lower()
        if any(word in normalized for word in {"porsche", "ferrari", "lamborghini", "bmw", "mercedes", "audi", "car", "vehicle"}):
            return "car_report"
        if any(word in normalized for word in {"apple", "google", "microsoft", "openai", "amazon", "company", "brand"}):
            return "company_report"
        if any(word in normalized for word in {"biography", "founder", "ceo", "person"}):
            return "biography_report"
        if any(word in normalized for word in {"iphone", "macbook", "product", "model"}):
            return "product_report"
        return "general_topic_report"

    def sections(self, topic: str, report_type: str) -> list[ReportSection]:
        if report_type == "car_report":
            return [
                ReportSection(
                    "Market Position",
                    [
                        f"{topic} is best read as a specialist performance product rather than a conventional sports-car upgrade.",
                        "The value proposition is built around circuit speed, repeatability, steering precision, and the emotional appeal of a naturally aspirated engine.",
                    ],
                    ["Track-first positioning", "Halo effect for the model line", "High enthusiast and collector visibility"],
                ),
                ReportSection(
                    "History / Evolution",
                    [
                        "The GT3 RS lineage has consistently moved the 911 platform closer to motorsport practice while remaining road legal.",
                        "Each generation tends to sharpen aerodynamics, chassis control, tire capability, and power delivery rather than chasing comfort-led refinement.",
                    ],
                    ["Motorsport-derived identity", "Increasing aero sophistication", "Clear separation from standard Carrera and GT3 variants"],
                ),
                ReportSection(
                    "Variants / Generations",
                    [
                        "A useful comparison should separate standard GT3, GT3 Touring, and GT3 RS because they solve different owner problems.",
                        "The RS sits at the most uncompromising end: more visual aggression, more downforce, and more track-oriented setup choices.",
                    ],
                    ["GT3: focused but more restrained", "GT3 Touring: discreet road-biased expression", "GT3 RS: maximum track and aero statement"],
                ),
                ReportSection(
                    "Performance Interpretation",
                    [
                        "The headline numbers are impressive, but the analyst readout should focus on why the car is fast repeatedly, not only once.",
                        "Aerodynamic load, braking confidence, tire management, and gearbox calibration are central to how the car converts power into lap time.",
                    ],
                    ["Power is only one input", "Aero and chassis create sustained pace", "Top speed is deliberately less important than cornering performance"],
                ),
                ReportSection(
                    "Design and Aerodynamics",
                    [
                        "The bodywork is functional design: vents, wings, ducts, and surface breaks are there to manage air rather than decorate the silhouette.",
                        "A premium report should treat the aggressive appearance as evidence of engineering priorities, not simply as styling theater.",
                    ],
                    ["Large active aero surfaces", "Cooling and pressure management", "Visual identity driven by function"],
                ),
                ReportSection(
                    "Technology and Driver Interface",
                    [
                        "The technical story is less about convenience features and more about adjustability, feedback, and track-readiness.",
                        "The most relevant systems are those that help the driver place the car accurately and repeat performance over multiple hard laps.",
                    ],
                    ["Performance calibration", "Driver feedback", "Motorsport-adjacent controls"],
                ),
                ReportSection(
                    "Ownership Lens",
                    [
                        "For a buyer or enthusiast, the key question is not whether the car is universally practical; it is whether the specialization matches the intended use.",
                        "The RS makes the strongest sense when track use, collection value, or deep brand enthusiasm outweigh daily comfort requirements.",
                    ],
                    ["Exceptional capability", "Compromised comfort", "High emotional and collector pull"],
                ),
            ]
        if report_type == "company_report":
            return [
                ReportSection("Company Overview", [f"{topic} is summarized as an organization, brand, or business subject."], ["Identity", "Market role", "Product ecosystem"]),
                ReportSection("History", [f"This section organizes the origin and major milestones of {topic}."], ["Founding", "Growth", "Major strategic shifts"]),
                ReportSection("Products / Services", [f"Core products and services related to {topic} are grouped for quick scanning."], ["Main offerings", "Customer segments", "Competitive position"]),
                ReportSection("Outlook", [f"The report leaves room for verified current data about {topic} when live research is added."], ["Risks", "Opportunities", "Future research"]),
            ]
        if report_type == "biography_report":
            return [
                ReportSection("Background", [f"{topic} is structured as a person-focused report."], ["Early context", "Education or formation", "Public identity"]),
                ReportSection("Career / Work", [f"Career milestones and major work related to {topic} are organized here."], ["Roles", "Projects", "Achievements"]),
                ReportSection("Impact", [f"This section explains the significance and influence of {topic}."], ["Contribution", "Recognition", "Legacy"]),
            ]
        if report_type == "product_report":
            return [
                ReportSection("Product Overview", [f"{topic} is summarized as a product or model."], ["Purpose", "Audience", "Positioning"]),
                ReportSection("Features", [f"Key features and differentiators for {topic} are grouped here."], ["Design", "Technology", "Usability"]),
                ReportSection("Comparison Notes", [f"Future comparison reports can compare {topic} against alternatives."], ["Strengths", "Tradeoffs", "Comparable products"]),
            ]
        return [
            ReportSection("Overview", [f"{topic} is organized as a general research subject."], ["Definition", "Context", "Why it matters"]),
            ReportSection("Background", [f"This section captures background and development for {topic}."], ["History", "Related areas", "Current understanding"]),
            ReportSection("Key Themes", [f"Important themes for {topic} are grouped for quick review."], ["Main ideas", "Examples", "Open questions"]),
        ]
