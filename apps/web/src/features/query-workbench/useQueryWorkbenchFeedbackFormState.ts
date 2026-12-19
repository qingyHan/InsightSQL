import { useEffect, useState } from "react";

export function useQueryWorkbenchFeedbackFormState(activeSessionId?: string) {
  const [feedbackSubmitting, setFeedbackSubmitting] = useState(false);
  const [feedbackType, setFeedbackType] = useState("result_quality");
  const [feedbackHelpful, setFeedbackHelpful] = useState(true);
  const [feedbackRating, setFeedbackRating] = useState(4);
  const [feedbackComment, setFeedbackComment] = useState("");
  const [feedbackTags, setFeedbackTags] = useState<string[]>([]);

  useEffect(() => {
    setFeedbackSubmitting(false);
    setFeedbackType("result_quality");
    setFeedbackHelpful(true);
    setFeedbackRating(4);
    setFeedbackComment("");
    setFeedbackTags([]);
  }, [activeSessionId]);

  return {
    feedbackSubmitting,
    setFeedbackSubmitting,
    feedbackType,
    setFeedbackType,
    feedbackHelpful,
    setFeedbackHelpful,
    feedbackRating,
    setFeedbackRating,
    feedbackComment,
    setFeedbackComment,
    feedbackTags,
    setFeedbackTags,
  };
}
