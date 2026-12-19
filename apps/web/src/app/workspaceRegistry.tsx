import type { ComponentType } from "react";
import {
  AlertOutlined,
  ApiOutlined,
  AuditOutlined,
  DatabaseOutlined,
  DeploymentUnitOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
  UnorderedListOutlined,
} from "@ant-design/icons";

export type WorkspaceKey =
  "workbench" | "alerts" | "datasource" | "semantic" | "task-center" | "local-llm" | "access-control" | "training-ops";

export type WorkspaceGroup = "分析" | "数据" | "运营" | "治理";

export interface WorkspaceDefinition {
  key: WorkspaceKey;
  label: string;
  shortLabel: string;
  description: string;
  group: WorkspaceGroup;
  icon: ComponentType<{ className?: string }>;
  mobilePrimary?: boolean;
}

export const WORKSPACE_REGISTRY: readonly WorkspaceDefinition[] = [
  {
    key: "workbench",
    label: "查询工作台",
    shortLabel: "查询",
    description: "提出业务问题，验证语义并获得可追溯结果",
    group: "分析",
    icon: SearchOutlined,
    mobilePrimary: true,
  },
  {
    key: "alerts",
    label: "主动洞察",
    shortLabel: "洞察",
    description: "处理规则触发的异常、趋势和业务提醒",
    group: "分析",
    icon: AlertOutlined,
    mobilePrimary: true,
  },
  {
    key: "datasource",
    label: "数据源",
    shortLabel: "数据源",
    description: "管理连接、同步状态和可查询数据范围",
    group: "数据",
    icon: DatabaseOutlined,
  },
  {
    key: "semantic",
    label: "语义模型",
    shortLabel: "语义",
    description: "维护指标、维度、术语和查询约束",
    group: "数据",
    icon: DeploymentUnitOutlined,
  },
  {
    key: "task-center",
    label: "任务中心",
    shortLabel: "任务",
    description: "跟踪后台任务、失败原因和处理进度",
    group: "运营",
    icon: UnorderedListOutlined,
    mobilePrimary: true,
  },
  {
    key: "local-llm",
    label: "模型运行时",
    shortLabel: "模型",
    description: "查看当前模型提供方、连通性和运行参数",
    group: "运营",
    icon: ApiOutlined,
  },
  {
    key: "access-control",
    label: "权限与审计",
    shortLabel: "权限",
    description: "检查安全基线、角色范围和审计证据",
    group: "治理",
    icon: SafetyCertificateOutlined,
  },
  {
    key: "training-ops",
    label: "训练与交付",
    shortLabel: "交付",
    description: "管理反馈闭环、训练运营和交付判断",
    group: "治理",
    icon: AuditOutlined,
  },
];

export const WORKSPACE_GROUPS: readonly WorkspaceGroup[] = ["分析", "数据", "运营", "治理"];

export function getWorkspaceDefinition(key: string) {
  return WORKSPACE_REGISTRY.find((workspace) => workspace.key === key) ?? WORKSPACE_REGISTRY[0];
}
