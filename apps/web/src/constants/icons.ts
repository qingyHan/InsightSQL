/**
 * 统一的图标映射常量
 * 用于保持整个应用的图标使用一致性
 */

import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  ExclamationCircleOutlined,
  InfoCircleOutlined,
  LoadingOutlined,
  PlusOutlined,
  EditOutlined,
  DeleteOutlined,
  SearchOutlined,
  FilterOutlined,
  DownloadOutlined,
  UploadOutlined,
  ReloadOutlined,
  SettingOutlined,
  UserOutlined,
  DatabaseOutlined,
  FileTextOutlined,
  BarChartOutlined,
  SafetyOutlined,
  BellOutlined,
  EyeOutlined,
  EyeInvisibleOutlined,
  CopyOutlined,
  SaveOutlined,
  SendOutlined,
  QuestionCircleOutlined,
  LockOutlined,
  UnlockOutlined,
  TeamOutlined,
  FolderOutlined,
  FileOutlined,
  ApiOutlined,
  CodeOutlined,
  BugOutlined,
  RocketOutlined,
  ThunderboltOutlined,
  ClockCircleOutlined,
  CalendarOutlined,
  EnvironmentOutlined,
  GlobalOutlined,
  LinkOutlined,
  MailOutlined,
  PhoneOutlined,
  HomeOutlined,
  AppstoreOutlined,
  MenuOutlined,
  CloseOutlined,
  LeftOutlined,
  RightOutlined,
  UpOutlined,
  DownOutlined,
  DoubleLeftOutlined,
  DoubleRightOutlined,
  CaretUpOutlined,
  CaretDownOutlined,
  CaretLeftOutlined,
  CaretRightOutlined,
  MoreOutlined,
  EllipsisOutlined,
  FullscreenOutlined,
  FullscreenExitOutlined,
  ZoomInOutlined,
  ZoomOutOutlined,
  SyncOutlined,
  UndoOutlined,
  RedoOutlined,
  FormOutlined,
  TableOutlined,
  OrderedListOutlined,
  CheckOutlined,
  MinusOutlined,
  PlusCircleOutlined,
  MinusCircleOutlined,
  StarOutlined,
  StarFilled,
  HeartOutlined,
  HeartFilled,
  LikeOutlined,
  DislikeOutlined,
  MessageOutlined,
  CommentOutlined,
  ShareAltOutlined,
  ExportOutlined,
  ImportOutlined,
  PrinterOutlined,
  ScanOutlined,
  CameraOutlined,
  PictureOutlined,
  PlayCircleOutlined,
  PauseCircleOutlined,
  StopOutlined,
  ForwardOutlined,
  BackwardOutlined,
  FastForwardOutlined,
  FastBackwardOutlined,
} from "@ant-design/icons";

/**
 * 状态图标映射
 */
export const STATUS_ICONS = {
  success: CheckCircleOutlined,
  error: CloseCircleOutlined,
  warning: ExclamationCircleOutlined,
  info: InfoCircleOutlined,
  loading: LoadingOutlined,
  question: QuestionCircleOutlined,
} as const;

/**
 * 操作图标映射
 */
export const ACTION_ICONS = {
  add: PlusOutlined,
  edit: EditOutlined,
  delete: DeleteOutlined,
  search: SearchOutlined,
  filter: FilterOutlined,
  download: DownloadOutlined,
  upload: UploadOutlined,
  refresh: ReloadOutlined,
  reload: SyncOutlined,
  settings: SettingOutlined,
  save: SaveOutlined,
  send: SendOutlined,
  copy: CopyOutlined,
  export: ExportOutlined,
  import: ImportOutlined,
  print: PrinterOutlined,
  undo: UndoOutlined,
  redo: RedoOutlined,
} as const;

/**
 * 实体图标映射
 */
export const ENTITY_ICONS = {
  user: UserOutlined,
  team: TeamOutlined,
  database: DatabaseOutlined,
  datasource: DatabaseOutlined,
  file: FileOutlined,
  folder: FolderOutlined,
  document: FileTextOutlined,
  chart: BarChartOutlined,
  api: ApiOutlined,
  code: CodeOutlined,
  security: SafetyOutlined,
  lock: LockOutlined,
  unlock: UnlockOutlined,
  alert: BellOutlined,
  notification: BellOutlined,
} as const;

/**
 * 导航图标映射
 */
export const NAVIGATION_ICONS = {
  home: HomeOutlined,
  menu: MenuOutlined,
  apps: AppstoreOutlined,
  close: CloseOutlined,
  left: LeftOutlined,
  right: RightOutlined,
  up: UpOutlined,
  down: DownOutlined,
  doubleLeft: DoubleLeftOutlined,
  doubleRight: DoubleRightOutlined,
  caretUp: CaretUpOutlined,
  caretDown: CaretDownOutlined,
  caretLeft: CaretLeftOutlined,
  caretRight: CaretRightOutlined,
  more: MoreOutlined,
  ellipsis: EllipsisOutlined,
} as const;

/**
 * 视图图标映射
 */
export const VIEW_ICONS = {
  visible: EyeOutlined,
  hidden: EyeInvisibleOutlined,
  fullscreen: FullscreenOutlined,
  exitFullscreen: FullscreenExitOutlined,
  zoomIn: ZoomInOutlined,
  zoomOut: ZoomOutOutlined,
  table: TableOutlined,
  list: OrderedListOutlined,
  grid: AppstoreOutlined,
} as const;

/**
 * 时间图标映射
 */
export const TIME_ICONS = {
  clock: ClockCircleOutlined,
  calendar: CalendarOutlined,
} as const;

/**
 * 通信图标映射
 */
export const COMMUNICATION_ICONS = {
  mail: MailOutlined,
  phone: PhoneOutlined,
  message: MessageOutlined,
  comment: CommentOutlined,
  share: ShareAltOutlined,
  link: LinkOutlined,
} as const;

/**
 * 地理图标映射
 */
export const GEO_ICONS = {
  location: EnvironmentOutlined,
  global: GlobalOutlined,
} as const;

/**
 * 媒体图标映射
 */
export const MEDIA_ICONS = {
  camera: CameraOutlined,
  picture: PictureOutlined,
  play: PlayCircleOutlined,
  pause: PauseCircleOutlined,
  stop: StopOutlined,
  forward: ForwardOutlined,
  backward: BackwardOutlined,
  fastForward: FastForwardOutlined,
  fastBackward: FastBackwardOutlined,
} as const;

/**
 * 反馈图标映射
 */
export const FEEDBACK_ICONS = {
  like: LikeOutlined,
  dislike: DislikeOutlined,
  star: StarOutlined,
  starFilled: StarFilled,
  heart: HeartOutlined,
  heartFilled: HeartFilled,
} as const;

/**
 * 特殊图标映射
 */
export const SPECIAL_ICONS = {
  bug: BugOutlined,
  rocket: RocketOutlined,
  thunder: ThunderboltOutlined,
  form: FormOutlined,
  scan: ScanOutlined,
  check: CheckOutlined,
  minus: MinusOutlined,
  plusCircle: PlusCircleOutlined,
  minusCircle: MinusCircleOutlined,
} as const;

/**
 * 获取状态图标
 */
export function getStatusIcon(status: keyof typeof STATUS_ICONS) {
  return STATUS_ICONS[status];
}

/**
 * 获取操作图标
 */
export function getActionIcon(action: keyof typeof ACTION_ICONS) {
  return ACTION_ICONS[action];
}

/**
 * 获取实体图标
 */
export function getEntityIcon(entity: keyof typeof ENTITY_ICONS) {
  return ENTITY_ICONS[entity];
}

// 类型导出
export type StatusIconType = keyof typeof STATUS_ICONS;
export type ActionIconType = keyof typeof ACTION_ICONS;
export type EntityIconType = keyof typeof ENTITY_ICONS;
export type NavigationIconType = keyof typeof NAVIGATION_ICONS;
export type ViewIconType = keyof typeof VIEW_ICONS;
