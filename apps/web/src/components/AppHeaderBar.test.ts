// 前端测试：覆盖 AppHeaderBar 鉴权标签和用户身份展示逻辑。

import { describe, expect, it } from "vitest";

import { getActorModeLabel } from "./AppHeaderBar";

describe("AppHeaderBar auth label", () => {
  it("明确展示受信代理身份来源", () => {
    expect(getActorModeLabel(true, "trusted_proxy_headers")).toBe("受信代理注入身份头");
  });

  it("明确展示未认证状态", () => {
    expect(getActorModeLabel(false, "unauthenticated")).toBe("当前身份尚未通过验证");
  });

  it("明确展示客户端直传身份来源", () => {
    expect(getActorModeLabel(true, "trusted_headers")).toBe("客户端直传身份头");
  });
});
