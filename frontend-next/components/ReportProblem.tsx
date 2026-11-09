import Link from "next/link";
import { reportProblemHref } from "@/lib/feedback";
import type { AppFeedbackArea } from "@/lib/types";

/**
 * "Report a problem" beside an error that is not the user's to fix (a page
 * that would not load, a change that was not saved). It opens Send feedback
 * at "Something went wrong" with `area` chosen, so telling us takes one
 * sentence while they still remember what happened. Many older users blame
 * themselves and would not go looking for Settings → Send feedback.
 */
export function ReportProblem({ area }: { area: AppFeedbackArea }) {
  return (
    <Link className="btn-link report-problem" href={reportProblemHref(area)}>
      Report a problem
    </Link>
  );
}
