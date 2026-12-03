"""Profitability analysis and effective rate calculation."""

from __future__ import annotations

from pathlib import Path

from packages.ai_cost.amounts import CostSource, cost_amount
from packages.storage_utils import (
    StateError,
    atomic_write_json,
    atomic_write_text,
    safe_read_json,
)
from packages.work.storage import load_work_session, sessions_dir

from .models import ProfitabilityReport, TimeLog, round_metric


class ProfitabilityCalculator:
    """Calculates profitability, margins, and effective hourly rate for a job."""

    def calculate(self, job_id: str, job_dir: Path) -> ProfitabilityReport:
        """Compute financial performance metrics for a job."""
        client = ""
        job_file = job_dir / "job.json"
        if job_file.exists():
            try:
                job_data = safe_read_json(job_file)
                client = str(job_data.get("client", ""))
            except (OSError, StateError, ValueError):
                pass

        # 1. Quote / Revenue & Estimated Hours from estimate.json
        quote_price = 0.0
        estimated_hours = 0.0
        estimate_file = job_dir / "analysis" / "estimate.json"
        if estimate_file.exists():
            try:
                est_data = safe_read_json(estimate_file)
                quote_price = float(est_data.get("price_pln", 0.0))
                estimated_hours = float(est_data.get("hours", 0.0))
            except (OSError, StateError, ValueError):
                pass

        ai_costs, ai_cost_source = self._ai_cost(job_id, job_dir)

        # 3. Tracked Time from time-log.json
        time_log_file = job_dir / "work" / "time-log.json"
        tracked_hours = 0.0
        if time_log_file.exists():
            try:
                log_data = safe_read_json(time_log_file)
                t_log = TimeLog.from_dict(log_data)
                tracked_hours = t_log.total_duration_hours
            except (OSError, StateError, ValueError):
                pass

        # 4. Metrics calculation
        net_profit = None if ai_costs is None else quote_price - ai_costs
        profit_margin = effective_rate = None
        if net_profit is not None:
            profit_margin = net_profit / quote_price * 100.0 if quote_price > 0 else 0.0
            effective_rate = net_profit / tracked_hours if tracked_hours > 0 else 0.0
        variance = (
            ((tracked_hours - estimated_hours) / estimated_hours * 100.0)
            if estimated_hours > 0
            else 0.0
        )

        report = ProfitabilityReport(
            job_id=job_id,
            client=client,
            quote_price_pln=quote_price,
            total_tracked_hours=tracked_hours,
            effective_hourly_rate_pln=round_metric(effective_rate, 2),
            estimated_hours=estimated_hours,
            hours_variance_percent=round(variance, 1),
            ai_costs_pln=round_metric(ai_costs, 2),
            ai_cost_source=ai_cost_source,
            net_profit_pln=round_metric(net_profit, 2),
            profit_margin_percent=round_metric(profit_margin, 1),
        )

        # 5. Persist artifacts
        self.save_report(report, job_dir)
        return report

    @staticmethod
    def _ai_cost(job_id: str, job_dir: Path) -> tuple[float | None, CostSource]:
        # Use the complete session total, or the whole-job intake estimate.
        # Never add a partial total to the intake estimate.
        try:
            paths = [
                path
                for path in sessions_dir(job_dir).iterdir()
                if path.name.startswith("WORK-") and path.suffix == ".json"
            ]
            total = 0.0
            source: CostSource = "measured"
            for path in paths:
                session = load_work_session(path)
                if session.job_id != job_id.upper() or session.ai_cost_pln is None:
                    break
                total += session.ai_cost_pln
                if session.ai_cost_source == "estimated":
                    source = "estimated"
            else:
                if paths and cost_amount(total) is not None:
                    return total, source
        except (OSError, StateError, ValueError, TypeError, KeyError, OverflowError):
            pass

        try:
            estimate = safe_read_json(job_dir / "analysis" / "ai-cost.json")
        except (OSError, StateError, ValueError):
            return None, "unknown"
        for key in ("cost_pln_expected", "estimated_cost_pln"):
            amount = cost_amount(estimate.get(key))
            if amount is not None:
                return amount, "estimated"
        return None, "unknown"

    def save_report(self, report: ProfitabilityReport, job_dir: Path) -> dict[str, Path]:
        """Save report JSON and Markdown in analysis directory."""
        analysis_dir = job_dir / "analysis"
        analysis_dir.mkdir(parents=True, exist_ok=True)

        json_path = analysis_dir / "profitability.json"
        atomic_write_json(json_path, report.to_dict())

        md_path = analysis_dir / "profitability-report.md"
        atomic_write_text(md_path, report.to_markdown())

        return {"json": json_path, "report": md_path}
