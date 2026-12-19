import { createContext, useContext } from "react";

import type { QuerySessionFeedback } from "../../../types/api";

export interface QueryWorkbenchFeedbackContextValue {
  feedbackEntries: QuerySessionFeedback[];
  feedbackHelpfulCount: number;
  visualizationPreferenceCount: number;
  feedbackAverageRating?: number;
  feedbackType: string;
  setFeedbackType: (value: string) => void;
  feedbackHelpful: boolean;
  setFeedbackHelpful: (value: boolean) => void;
  feedbackRating: number;
  setFeedbackRating: (value: number) => void;
  feedbackComment: string;
  setFeedbackComment: (value: string) => void;
  feedbackTags: string[];
  setFeedbackTags: (value: string[]) => void;
  feedbackSubmitting: boolean;
  handleSubmitFeedback: () => Promise<void>;
}

export const QueryWorkbenchFeedbackContext =
  createContext<QueryWorkbenchFeedbackContextValue | null>(null);

export function useQueryWorkbenchFeedback(): QueryWorkbenchFeedbackContextValue {
  const ctx = useContext(QueryWorkbenchFeedbackContext);
  if (!ctx) {
    throw new Error(
      "useQueryWorkbenchFeedback must be used within QueryWorkbenchFeedbackContext.Provider",
    );
  }
  return ctx;
}
