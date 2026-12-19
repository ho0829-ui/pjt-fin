import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type AdvisorAssignmentDetail = components["schemas"]["AdvisorAssignmentDetail"];
export type AdvisorQuestionItem = components["schemas"]["AdvisorQuestionItem"];

export async function getAdvisorAssignment(assignmentId: number): Promise<AdvisorAssignmentDetail> {
  const res = await apiClient.get<ApiEnvelope<AdvisorAssignmentDetail>>(
    `/advisor/assignments/${assignmentId}`,
  );
  return unwrap(res).data;
}
