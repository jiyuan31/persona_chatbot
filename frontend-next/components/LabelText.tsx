import { Fragment } from "react";
import { chineseRuns } from "@/lib/scriptRuns";

/** An option's words, with any Chinese characters marked as Chinese for screen readers. */
export function LabelText({ text }: { text: string }) {
  return (
    <>
      {chineseRuns(text).map((p, i) =>
        p.chinese ? (
          <span key={i} lang="zh-Hans">
            {p.text}
          </span>
        ) : (
          <Fragment key={i}>{p.text}</Fragment>
        ),
      )}
    </>
  );
}
