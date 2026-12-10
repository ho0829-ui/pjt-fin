import { useState } from "react";
import { Link } from "react-router";

import type { AiAccessReason } from "./aiState";

interface AiAccessNoticeProps {
  reason: AiAccessReason;
  /** 인증 메일 재발송 (`POST /auth/verify-email/resend`). 인증 PR에서 연결한다 */
  onResend?: () => Promise<unknown>;
  loginHref?: string;
  /** 바깥 여백. 패널 안에 넣을 때는 "p-0" */
  className?: string;
}

type ResendStatus = "idle" | "sending" | "sent" | "failed";

const COPY: Record<AiAccessReason, { title: string; description: string }> = {
  email_not_verified: {
    title: "이메일 인증이 필요해요",
    description: "AI 조교는 이메일 인증을 마친 연구원만 쓸 수 있어요.",
  },
  guest: {
    title: "게스트는 AI 조교를 쓸 수 없어요",
    description: "로그인하면 조교에게 질문하고 기록도 남길 수 있어요.",
  },
  anonymous: {
    title: "로그인하면 조교에게 물어볼 수 있어요",
    description: "실험·퀴즈는 로그인 없이도 할 수 있지만, AI 조교는 로그인이 필요해요.",
  },
};

const buttonClass =
  "inline-flex min-h-touch items-center rounded-panel-sm border border-panel-line px-4 text-sm hover:bg-card disabled:opacity-60";

/** AI를 쓸 수 없는 이유 안내: 이메일 미인증(EMAIL_NOT_VERIFIED)·게스트·비로그인 */
export function AiAccessNotice({
  reason,
  onResend,
  loginHref = "/login",
  className = "p-6",
}: AiAccessNoticeProps) {
  const [status, setStatus] = useState<ResendStatus>("idle");
  const { title, description } = COPY[reason];

  async function resend() {
    if (!onResend) return;
    setStatus("sending");
    try {
      await onResend();
      setStatus("sent");
    } catch {
      setStatus("failed");
    }
  }

  return (
    <div className={`flex flex-col items-start gap-2 ${className}`}>
      <p className="font-medium text-ink-strong">{title}</p>
      <p className="text-sm text-ink-muted">{description}</p>
      {reason === "email_not_verified" ? (
        onResend && (
          <>
            <button
              type="button"
              className={buttonClass}
              onClick={() => void resend()}
              disabled={status === "sending" || status === "sent"}
            >
              {status === "sending"
                ? "보내는 중…"
                : status === "sent"
                  ? "인증 메일을 보냈어요"
                  : "인증 메일 다시 받기"}
            </button>
            {/* 정적 안내는 그대로 두고, 바뀌는 결과 문구만 읽어 준다 */}
            <p aria-live="polite" className="text-xs text-ink-subtle empty:hidden">
              {status === "sent"
                ? "인증 메일을 보냈어요. 메일함을 확인해 주세요."
                : status === "failed"
                  ? "메일을 보내지 못했어요. 잠시 후 다시 시도해 주세요."
                  : ""}
            </p>
          </>
        )
      ) : (
        <Link to={loginHref} className={buttonClass}>
          로그인
        </Link>
      )}
    </div>
  );
}
