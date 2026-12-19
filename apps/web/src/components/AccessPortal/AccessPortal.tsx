import { EyeInvisibleOutlined, EyeOutlined, LockOutlined } from "@ant-design/icons";
import { useEffect, useRef, useState, type FormEvent } from "react";

import styles from "./AccessPortal.module.css";

type AuthStatus = "idle" | "loading" | "error";

interface AccessPortalProps {
  expectedAccessCode: string;
  onAccessGranted: () => void;
}

export function AccessPortal({ expectedAccessCode, onAccessGranted }: AccessPortalProps) {
  const [accessCode, setAccessCode] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [status, setStatus] = useState<AuthStatus>("idle");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => inputRef.current?.focus(), []);

  async function handleVerify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessCode.trim() || status === "loading") return;
    setStatus("loading");
    await new Promise((resolve) => window.setTimeout(resolve, 220));
    if (accessCode.trim() === expectedAccessCode) {
      onAccessGranted();
      return;
    }
    setStatus("error");
    inputRef.current?.focus();
  }

  return (
    <main className={styles.portal}>
      <section className={styles.contextPanel} aria-labelledby="access-title">
        <div className={styles.brand}>
          <img className={styles.brandMark} src="/favicon.svg" alt="" aria-hidden="true" />
          <span>
            <strong>InsightSQL</strong>
            <small>INTELLIGENCE CONSOLE</small>
          </span>
        </div>
        <div className={styles.contextCopy}>
          <span className={styles.eyebrow}>企业分析工作台</span>
          <h1 id="access-title">可信分析，清晰抵达</h1>
          <p>在受控语义、只读执行和完整证据链中完成业务分析。</p>
        </div>
      </section>

      <section className={styles.accessPanel} aria-label="演示访问验证">
        <div className={styles.accessHeading}>
          <span className={styles.lockIcon}>
            <LockOutlined />
          </span>
          <div>
            <span className={styles.eyebrow}>访问验证</span>
            <h2>进入工作台</h2>
          </div>
        </div>
        <p className={styles.description}>验证当前环境的访问凭证。</p>

        <form className={styles.form} onSubmit={handleVerify} noValidate>
          <label htmlFor="access-code">演示访问码</label>
          <div className={styles.inputRow}>
            <input
              ref={inputRef}
              id="access-code"
              type={showPassword ? "text" : "password"}
              value={accessCode}
              onChange={(event) => {
                setAccessCode(event.target.value);
                if (status === "error") setStatus("idle");
              }}
              disabled={status === "loading"}
              autoComplete="current-password"
              aria-invalid={status === "error"}
              aria-describedby={status === "error" ? "access-error" : "access-help"}
            />
            <button
              type="button"
              className={styles.visibilityButton}
              onClick={() => setShowPassword((current) => !current)}
              aria-label={showPassword ? "隐藏访问码" : "显示访问码"}
            >
              {showPassword ? <EyeInvisibleOutlined /> : <EyeOutlined />}
            </button>
          </div>
          <span id="access-help" className={styles.helpText}>访问码由管理员提供。</span>
          {status === "error" ? (
            <div id="access-error" className={styles.errorMessage} role="alert">
              访问码不正确，请重新输入。
            </div>
          ) : null}
          <button type="submit" className={styles.submitButton} disabled={!accessCode.trim() || status === "loading"}>
            {status === "loading" ? "正在验证..." : "验证并进入"}
          </button>
        </form>
      </section>
    </main>
  );
}
