import React, { useState } from "react";
import ReactDOM from "react-dom/client";
import "antd/dist/reset.css";

import App from "./App";
import { AccessPortal } from "./components/AccessPortal/AccessPortal";
import "./styles.css";
import "./styles/workbench.css";
import "./styles/foundations.css";
import "./styles/shell.css";
import "./styles/features.css";
import "./styles/responsive.css";

const RootComponent = () => {
  const accessPortalEnabled = import.meta.env.VITE_ENABLE_ACCESS_PORTAL === "true";
  const expectedAccessCode = import.meta.env.VITE_DEMO_ACCESS_CODE ?? "";
  const [hasAccess, setHasAccess] = useState(() => {
    if (!accessPortalEnabled) return true;
    return sessionStorage.getItem("insight_access_granted") === "true";
  });

  if (!hasAccess) {
    return (
      <AccessPortal
        expectedAccessCode={expectedAccessCode}
        onAccessGranted={() => {
          sessionStorage.setItem("insight_access_granted", "true");
          setHasAccess(true);
        }}
      />
    );
  }

  return <App />;
};

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <RootComponent />
  </React.StrictMode>,
);
