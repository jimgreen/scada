/* SCADA 全站多语言（zh-CN / en-US / ru-RU）与多风格主题引擎。
 * 支持全部 14 套 Design Tokens 预设：
 * 浅色：minimalist-light / arctic-frost / warm-paper / slate-daylight / bento-grid / editorial
 * 暗色：precision-dark / ocean-slate / nord-dark / industrial-amber / glassmorphism / sci-fi-cyan / sci-fi-purple / sci-fi-matrix
 * 三层多语言能力：全站三语精确词典 + 参数化动态模板规则 + TextNode/placeholder/title/aria-label/document.title 增量同步。
 * 无外部依赖、完全兼容严格 CSP（无内联脚本），支持 localStorage 持久化。
 */
(() => {
  "use strict";

  const THEME_KEY = "scada_ui_theme";
  const LANG_KEY = "scada_ui_lang";
  const THEMES = [
    "minimalist-light",
    "arctic-frost",
    "warm-paper",
    "slate-daylight",
    "bento-grid",
    "editorial",
    "precision-dark",
    "ocean-slate",
    "nord-dark",
    "industrial-amber",
    "glassmorphism",
    "sci-fi-cyan",
    "sci-fi-purple",
    "sci-fi-matrix",
  ];
  const LEGACY_THEME_MAP = {
    "sci-fi": "sci-fi-cyan",
    "neo-brutalism": "minimalist-light",
  };
  const DARK_THEMES = new Set([
    "precision-dark",
    "ocean-slate",
    "nord-dark",
    "industrial-amber",
    "glassmorphism",
    "sci-fi-cyan",
    "sci-fi-purple",
    "sci-fi-matrix",
  ]);
  const LANGS = ["zh-CN", "en-US", "ru-RU"];
  const TRANSLATED_ATTRS = ["placeholder", "title", "aria-label"];

  // 集中式三语基础控制键
  const I18N_DICT = {
    "zh-CN": {
      "ui.theme.label": "界面风格",
      "ui.theme.minimalist-light": "极简明亮",
      "ui.theme.arctic-frost": "极地冰蓝",
      "ui.theme.warm-paper": "护眼暖纸",
      "ui.theme.slate-daylight": "冷灰工程",
      "ui.theme.bento-grid": "便当盒网格",
      "ui.theme.editorial": "编辑杂志",
      "ui.theme.precision-dark": "精密暗黑",
      "ui.theme.ocean-slate": "深海工业蓝",
      "ui.theme.nord-dark": "北欧极夜",
      "ui.theme.industrial-amber": "碳黑琥珀",
      "ui.theme.glassmorphism": "毛玻璃拟态",
      "ui.theme.sci-fi-cyan": "科幻 · 电光青",
      "ui.theme.sci-fi-purple": "科幻 · 赛博紫",
      "ui.theme.sci-fi-matrix": "科幻 · 矩阵绿",
      "ui.lang.label": "界面语言",
    },
    "en-US": {
      "ui.theme.label": "UI Theme",
      "ui.theme.minimalist-light": "Minimalist Light",
      "ui.theme.arctic-frost": "Arctic Frost",
      "ui.theme.warm-paper": "Warm Paper",
      "ui.theme.slate-daylight": "Slate Daylight",
      "ui.theme.bento-grid": "Bento Grid",
      "ui.theme.editorial": "Editorial",
      "ui.theme.precision-dark": "Precision Dark",
      "ui.theme.ocean-slate": "Ocean Slate",
      "ui.theme.nord-dark": "Nord Dark",
      "ui.theme.industrial-amber": "Industrial Amber",
      "ui.theme.glassmorphism": "Glassmorphism",
      "ui.theme.sci-fi-cyan": "Sci-Fi · Cyan",
      "ui.theme.sci-fi-purple": "Sci-Fi · Cyber Purple",
      "ui.theme.sci-fi-matrix": "Sci-Fi · Matrix Green",
      "ui.lang.label": "Language",
    },
    "ru-RU": {
      "ui.theme.label": "Стиль интерфейса",
      "ui.theme.minimalist-light": "Светлый минимализм",
      "ui.theme.arctic-frost": "Арктический лёд",
      "ui.theme.warm-paper": "Тёплая бумага",
      "ui.theme.slate-daylight": "Инженерный серый",
      "ui.theme.bento-grid": "Сетка Бенто",
      "ui.theme.editorial": "Журнальный",
      "ui.theme.precision-dark": "Тёмный приборный",
      "ui.theme.ocean-slate": "Глубокий океан",
      "ui.theme.nord-dark": "Полярная ночь",
      "ui.theme.industrial-amber": "Янтарь и карбон",
      "ui.theme.glassmorphism": "Стекломорфизм",
      "ui.theme.sci-fi-cyan": "Sci-Fi · Циан",
      "ui.theme.sci-fi-purple": "Sci-Fi · Кибер-пурпур",
      "ui.theme.sci-fi-matrix": "Sci-Fi · Матрица",
      "ui.lang.label": "Язык интерфейса",
    },
  };

  // 全站精确三语词条表：[简体中文, 英文, 俄文]，启动时自动注册到 I18N_DICT
  const PHRASES = [
    // ==================== 确认对话框与高危操作 ====================
    ["请确认操作", "Confirm Action", "Подтверждение"],
    ["确认删除", "Confirm Delete", "Подтвердить удаление"],
    ["确认停止", "Confirm Stop", "Подтвердить остановку"],
    ["确认执行", "Confirm", "Подтвердить"],
    ["取消", "Cancel", "Отмена"],
    ["确定", "OK", "ОК"],
    ["确认", "Confirm", "Подтвердить"],
    ["该操作不可恢复，确认继续？", "This action cannot be undone. Continue?", "Действие необратимо. Продолжить?"],
    ["确认停止全部正在运行的服务与进程？", "Stop all running services and processes?", "Остановить все запущенные службы и процессы?"],
    ["确定删除当前通道的规约参数？", "Delete protocol parameters for this channel?", "Удалить параметры протокола этого канала?"],
    ["确定删除该通道及其四遥点？", "Delete this channel and all its points?", "Удалить этот канал и все его точки?"],
    ["确定删除该测点？", "Delete this point?", "Удалить эту точку?"],
    ["确认停止当前服务？", "Stop the current service?", "Остановить текущую службу?"],
    ["确认移除该实时曲线采样点？", "Remove this trend sampling point?", "Удалить эту точку из тренда?"],
    ["设为采样点", "Add Sampling Point", "Добавить точку выборки"],
    ["设为采样点（左轴）", "Add as Sampling Point (Left Axis)", "Добавить точку (левая ось)"],
    ["设为采样点（右轴）", "Add as Sampling Point (Right Axis)", "Добавить точку (правая ось)"],
    ["左轴显示", "Show on Left Axis", "Показать (левая ось)"],
    ["右轴显示", "Show on Right Axis", "Показать (правая ось)"],
    ["隐藏", "Hidden", "Скрыть"],
    ["曲线状态", "Plot State", "Отображение"],
    ["删除采样点", "Remove Sampling Point", "Удалить точку выборки"],
    ["在曲线中定位", "Locate in Trend Chart", "Показать на графике"],
    ["确认删除该采样点并移出实时曲线？", "Remove this sampling point from the live trend?", "Удалить эту точку выборки с графика?"],
    ["折叠上方表格（实时曲线全屏）", "Collapse Table (Expand Trend)", "Свернуть таблицу (развернуть график)"],
    ["隐藏下方实时曲线（表格全屏）", "Hide Trend (Expand Table)", "Скрыть график (развернуть таблицу)"],
    ["恢复显示上方表格", "Restore Table", "Показать таблицу"],
    ["恢复显示下方实时曲线", "Restore Live Trend", "Показать график"],
    ["展开下方实时曲线", "Expand Live Trend", "Развернуть график"],
    ["拖动调整高度 · 双击复位", "Drag to resize · Double-click to reset", "Тяните для изменения · Двойной клик — сброс"],
    ["拖动调整左右宽度 · 双击复位", "Drag to resize width · Double-click to reset", "Тяните ширину · Двойной клик — сброс"],
    ["折叠右侧状态栏", "Collapse Status Panel", "Свернуть панель состояния"],
    ["展开右侧状态栏", "Expand Status Panel", "Развернуть панель состояния"],
    ["折叠上方耗时表（明细全屏）", "Collapse Latency Table (Expand Details)", "Свернуть таблицу задержек"],
    ["折叠下方明细区（耗时表全屏）", "Collapse Details (Expand Latency Table)", "Свернуть детали"],
    ["转发指令入库", "Command Writes", "Запись команд"],
    ["显示状态写库", "Runtime Flush", "Сброс состояний"],
    ["Modbus 调度", "Modbus Queue", "Очередь Modbus"],
    ["已设为采样点（右键可管理或删除）", "Active sampling point (right-click to manage)", "Точка выборки активна (ПКМ для управления)"],
    ["接口文档", "API Docs", "Документация API"],
    ["通道、RTU 与四遥数据 API", "Channel, RTU & Four-Remote Data API", "API каналов, RTU и точек ТМ/ТУ"],

    // ==================== 顶栏、标题与模块名 ====================
    ["运行工作台", "Operations Workbench", "Рабочая панель"],
    ["协议服务", "Protocol Service", "Служба протоколов"],
    ["四遥转发", "Telemetry Forwarding", "Ретрансляция"],
    ["设备量测", "Device Measurements", "Измерения устройств"],
    ["SCADA · 运行工作台", "SCADA · Operations Workbench", "SCADA · Рабочая панель"],
    ["SCADA - 运行工作台", "SCADA - Operations Workbench", "SCADA — Рабочая панель"],
    ["SCADA · 进程监控", "SCADA · Process Monitor", "SCADA · Монитор процессов"],
    ["SCADA · 通信监控", "SCADA · Comm Monitor", "SCADA · Монитор связи"],
    ["SCADA · 通信测试", "SCADA · Comm Test", "SCADA · Тест связи"],
    ["SCADA · 运行诊断", "SCADA · Diagnostics", "SCADA · Диагностика"],
    ["SCADA · 指令追踪", "SCADA · Command Traces", "SCADA · Трасса команд"],
    ["SCADA · 数据 API", "SCADA · Data API", "SCADA · API данных"],
    ["SCADA · 通信 API", "SCADA · Comm API", "SCADA · API связи"],
    ["SCADA 首页", "SCADA Home", "Главная SCADA"],
    ["SCADA 进程监控", "SCADA Processes", "Процессы SCADA"],
    ["SCADA 通信监控", "SCADA Communications", "Связь SCADA"],
    ["SCADA 通信测试", "SCADA Comm Test", "Тест связи SCADA"],
    ["scdfe_c · 运行工作台", "scdfe_c · Operations", "scdfe_c · Панель"],
    ["scdfe_s · 协议服务", "scdfe_s · Protocols", "scdfe_s · Протоколы"],
    ["scdfe_s · 通信测试", "scdfe_s · Comm Test", "scdfe_s · Тест связи"],
    ["scdfe_s · 通道数据", "scdfe_s · Channels", "scdfe_s · Каналы"],
    ["scdfe_s · 四遥数据", "scdfe_s · Points", "scdfe_s · Точки ТМ/ТУ"],
    ["scdfe_s · 日志报文", "scdfe_s · Logs & Packets", "scdfe_s · Журналы"],
    ["scdfe_t · 四遥转发", "scdfe_t · Forwarding", "scdfe_t · Ретрансляция"],
    ["scdfe_t 四遥转发", "scdfe_t Forwarding", "scdfe_t Ретрансляция"],
    ["scdfe_t · 进程监控", "scdfe_t · Processes", "scdfe_t · Процессы"],
    ["scdfe_t · 通信监控", "scdfe_t · Communications", "scdfe_t · Связь"],
    ["scdfe_t · 通道数据", "scdfe_t · Channels", "scdfe_t · Каналы"],
    ["scdfe_t · 四遥数据", "scdfe_t · Points", "scdfe_t · Точки ТМ/ТУ"],
    ["scdfe_t · 日志报文", "scdfe_t · Logs & Packets", "scdfe_t · Журналы"],
    ["scdfe_d · 设备量测", "scdfe_d · Devices", "scdfe_d · Устройства"],
    ["运行诊断 · SCADA", "Diagnostics · SCADA", "Диагностика · SCADA"],
    ["指令追踪 · SCADA", "Command Traces · SCADA", "Трасса команд · SCADA"],
    ["采样管理 · SCADA", "Trend Manager · SCADA", "Тренды · SCADA"],
    ["客户端连接 · SCADA", "Connections · SCADA", "Подключения · SCADA"],
    ["IEC104 · SOE 事件", "IEC104 · SOE Events", "IEC104 · События SOE"],
    ["接口文档 ↗", "API Docs ↗", "API ↗"],
    ["API 文档", "API Docs", "Документация API"],
    ["返回工作台", "Back to Workbench", "На панель"],
    ["通信首页", "Comm Home", "Главная связи"],
    ["← 连接列表", "← Connections", "← Список подключений"],
    ["连接检查中…", "Checking…", "Проверка…"],
    ["连接检查中", "Checking…", "Проверка…"],
    ["Web 已连接", "Web Connected", "Подключено"],
    ["Web 连接失败", "Disconnected", "Нет связи"],
    ["连接失败", "Disconnected", "Нет связи"],
    ["5 秒刷新", "5s Auto", "Авто 5с"],
    ["实时刷新（2秒）", "Live (2s)", "Онлайн (2с)"],
    ["等待更新", "Pending", "Ожидание"],
    ["等待刷新", "Waiting…", "Ожидание…"],
    ["跳到页面内容", "Skip to content", "К содержимому"],
    ["选择数据库", "Database", "База данных"],
    ["切换数据库", "Switch Database", "Сменить БД"],
    ["当前数据库", "Current Database", "Текущая БД"],
    ["当前数据库路径", "Current DB Path", "Путь к БД"],
    ["数据库目录", "Database Directory", "Каталог БД"],
    ["数据库相对路径", "Relative DB Path", "Относит. путь БД"],
    ["工作区根目录", "Workspace Root", "Корень рабочей области"],
    ["运行态", "Runtime", "Среда"],
    ["运行态名称", "Runtime Name", "Имя среды"],
    ["场景", "Scene", "Сценарий"],
    ["场景名称", "Scene Name", "Имя сценария"],
    ["无运行态", "No Runtime", "Без среды"],
    ["无场景", "No Scene", "Без сценария"],
    ["当前目录", "Current Folder", "Текущий каталог"],
    ["上一级", "Up", "Вверх"],
    ["浏览", "Browse", "Обзор"],
    ["展开数据库目录", "Expand DB Tree", "Развернуть дерево БД"],
    ["收起数据库目录", "Collapse DB Tree", "Свернуть дерево БД"],
    ["新数据库文件名", "New DB Filename", "Имя файла БД"],
    ["新目录名称", "New Folder Name", "Имя папки"],
    ["选择源数据库", "Select Source DB", "Выбрать исходную БД"],
    ["选择设备模型数据库", "Select Model DB", "Выбрать БД модели"],
    ["独立模拟库", "Standalone Sim DB", "Автономная БД"],
    ["C/T 共享业务库", "Shared C/T DB", "Общая БД C/T"],
    ["模拟数据库", "Simulator DB", "БД симулятора"],
    ["源数据库", "Source DB", "Исходная БД"],
    ["源库不可用", "Source DB Unavailable", "Исходная БД недоступна"],

    // ==================== 侧边栏导航 ====================
    ["运行管理", "Operations", "Управление"],
    ["数据与定义", "Data & Schema", "Данные и схемы"],
    ["通信测试", "Comm Test", "Тест связи"],
    ["系统首页", "Overview", "Главная"],
    ["潮流图", "Power Flow", "Схема потоков"],
    ["设备图", "Devices", "Оборудование"],
    ["通信图", "Telemetry", "Связь и ТМ"],
    ["南极秦岭站综合能量管理系统", "Antarctic Qinling Station EMS", "ЭМС станции Циньлин"],
    ["站内一次接线与实时潮流图", "Primary Single-Line & Live Power Flow", "Однолинейная схема и потоки мощности"],
    ["流动箭头", "Flow Arrows", "Стрелки потока"],
    ["交流潮流", "AC Flow", "Поток AC"],
    ["直流潮流", "DC Flow", "Поток DC"],
    ["量测值", "Measurements", "Измерения"],
    ["设备名称", "Labels", "Названия"],
    ["设备日曲线", "24h Device Trend", "Суточный график"],
    ["在潮流图定位", "Locate in Diagram", "Найти на схеме"],
    ["查看设备日曲线", "View 24h Trend", "Суточный график"],
    ["运行总天数", "Operating Days", "Дней работы"],
    ["负荷总用电", "Total Load", "Потребление"],
    ["柴油总发电", "Diesel Gen", "Дизель-ген."],
    ["新能源总发电", "Renewable Gen", "ВИЭ генерация"],
    ["柴油总节约量", "Diesel Saved", "Экономия дизеля"],
    ["新能源", "Renewables", "ВИЭ"],
    ["风机总发电", "Wind Gen", "Ветрогенерация"],
    ["光伏总发电", "PV Gen", "Солнечная ген."],
    ["储能总发电", "Storage Output", "Накопители"],
    ["氢能总发电", "Hydrogen Gen", "Водород"],
    ["新能源占比", "Renewable Share", "Доля ВИЭ"],
    ["光伏", "PV", "СЭС"],
    ["风机", "Wind", "ВЭС"],
    ["制氢", "H2 Prod", "Электролиз"],
    ["氢电", "H2 Gen", "ТЭ H2"],
    ["柴发", "Diesel", "ДГУ"],
    ["电储", "BESS", "СНЭ"],
    ["负荷", "Load", "Нагрузка"],
    ["在线 RTU", "Online RTUs", "RTU в сети"],
    ["有效量测", "Valid Points", "Валидные точки"],
    ["总发电功率", "Total Gen", "Сумм. генерация"],
    ["总用电负荷", "Total Load", "Сумм. нагрузка"],
    ["RTU 状态", "RTU Status", "Статус RTU"],
    ["通信通道", "Channels", "Каналы связи"],
    ["实时在线", "Live Online", "В сети"],
    ["导出日志", "Export Logs", "Экспорт логов"],
    ["时间窗", "Window", "Интервал"],
    ["近 1 小时", "Last 1h", "За 1 ч"],
    ["近 6 小时", "Last 6h", "За 6 ч"],
    ["近 12 小时", "Last 12h", "За 12 ч"],
    ["近 24 小时", "Last 24h", "За 24 ч"],
    ["进程监控", "Processes", "Процессы"],
    ["通信监控", "Communications", "Каналы связи"],
    ["运行日志", "Runtime Logs", "Журнал работы"],
    ["日志报文", "Logs & Packets", "Журналы и кадры"],
    ["报文日志", "Packet Logs", "Кадры обмена"],
    ["SOE 事件", "SOE Events", "События SOE"],
    ["运行诊断", "Diagnostics", "Диагностика"],
    ["指令追踪", "Command Traces", "Трасса команд"],
    ["采样管理", "Trend Manager", "Тренды"],
    ["客户端连接", "Connections", "Подключения"],
    ["通道数据", "Channels", "Каналы"],
    ["四遥数据", "Four-Remote", "Точки ТМ/ТУ"],
    ["通道定义", "Channels", "Каналы"],
    ["RTU 定义", "RTUs", "Устройства RTU"],
    ["四遥定义", "Points", "Точки ТМ/ТУ"],
    ["协议参数", "Protocol Params", "Параметры"],
    ["规约参数", "Protocol Params", "Параметры"],
    ["辅助表", "Aux Tables", "Доп. таблицы"],
    ["通道配置", "Channel Config", "Параметры канала"],
    ["连接信息", "Connections", "Соединения"],
    ["连接详情", "Details", "Детали"],
    ["连接监控", "Conn Monitor", "Монитор связей"],
    ["连接记录", "Connections", "Подключения"],
    ["连接日志", "Conn Logs", "Журнал связей"],
    ["客户端连接详情", "Connection Details", "Детали подключения"],
    ["设备采集", "Collector", "Сбор данных"],
    ["设备量测采集", "Device Collector", "Сбор измерений"],
    ["采集与修改记录", "Audit & History", "История и аудит"],
    ["量测定义", "Mappings", "Привязки"],
    ["量测查询", "Live Values", "Текущие значения"],
    ["参数配置", "Parameters", "Настройки"],
    ["数据与定义子目录", "Data & Schema Menu", "Меню данных и схем"],

    // ==================== 通用按钮与筛选 ====================
    ["刷新", "Refresh", "Обновить"],
    ["刷新日志", "Refresh Logs", "Обновить"],
    ["刷新最新", "Latest", "Новые"],
    ["刷新并检查配置", "Refresh & Check", "Проверить"],
    ["查询", "Query", "Поиск"],
    ["查找", "Find", "Найти"],
    ["检索", "Search", "Поиск"],
    ["筛选", "Filter", "Фильтр"],
    ["清空", "Clear", "Сброс"],
    ["清空条件", "Reset", "Сбросить"],
    ["清除筛选", "Reset Filters", "Сбросить"],
    ["新增", "Add", "Добавить"],
    ["新建", "New", "Создать"],
    ["创建", "Create", "Создать"],
    ["编辑", "Edit", "Изменить"],
    ["删除", "Delete", "Удалить"],
    ["移除", "Remove", "Удалить"],
    ["保存", "Save", "Сохранить"],
    ["保存修改", "Save Changes", "Сохранить"],
    ["保存配置", "Save Config", "Сохранить"],
    ["保存配置并按需重载", "Save & Reload", "Сохранить и перезагрузить"],
    ["保存服务端配置", "Save Server Config", "Сохранить сервер"],
    ["保存规约参数", "Save Params", "Сохранить параметры"],
    ["删除规约参数", "Delete Params", "Удалить параметры"],
    ["保存测点", "Save Point", "Сохранить точку"],
    ["更新测点", "Update Point", "Обновить точку"],
    ["保存映射", "Save Mapping", "Сохранить связь"],
    ["保存关联", "Save Rule", "Сохранить правило"],
    ["保存保留时间", "Save Retention", "Сохранить срок"],
    ["保存间隔", "Save Interval", "Сохранить интервал"],
    ["取消", "Cancel", "Отмена"],
    ["关闭", "Close", "Закрыть"],
    ["确认", "Confirm", "Подтвердить"],
    ["确认操作", "Confirm Action", "Подтвердить"],
    ["确认删除", "Confirm Delete", "Удалить"],
    ["确认导入", "Confirm Import", "Импортировать"],
    ["确认下发", "Send Command", "Отправить"],
    ["确认结案", "Confirm Resolve", "Закрыть"],
    ["完成", "Done", "Готово"],
    ["应用", "Apply", "Применить"],
    ["启动", "Start", "Пуск"],
    ["停止", "Stop", "Стоп"],
    ["启动服务", "Start Service", "Запустить"],
    ["停止服务", "Stop Service", "Остановить"],
    ["启动服务端", "Start Server", "Запустить сервер"],
    ["停止服务端", "Stop Server", "Остановить сервер"],
    ["启动主站", "Start Master", "Запустить мастер"],
    ["停止主站", "Stop Master", "Остановить мастер"],
    ["启动总线", "Start Bus", "Запустить шину"],
    ["停止总线", "Stop Bus", "Остановить шину"],
    ["启动规约服务", "Start Protocol", "Запустить службу"],
    ["停止规约服务", "Stop Protocol", "Остановить службу"],
    ["一键启动全部", "Start All", "Запустить все"],
    ["一键停止全部", "Stop All", "Остановить все"],
    ["进程启停", "Start / Stop", "Пуск / Стоп"],
    ["启动调试", "Start Debug", "Отладка"],
    ["导出本批", "Export Batch", "Экспорт"],
    ["导出当前显示", "Export View", "Экспорт"],
    ["导出 CSV", "Export CSV", "Экспорт CSV"],
    ["导出 E 文件", "Export E-File", "Экспорт E-файла"],
    ["导入 E 文件", "Import E-File", "Импорт E-файла"],
    ["保存文件", "Save File", "Сохранить файл"],
    ["文件名", "File Name", "Имя файла"],
    ["E 文件", "E-File", "E-файл"],
    ["冲突策略", "Conflict Strategy", "При конфликте"],
    ["自动分配新编号（保留现有配置）", "Auto-assign new IDs (keep existing)", "Назначить новые ID (сохранить текущие)"],
    ["按原编号覆盖已有通道", "Overwrite existing IDs", "Перезаписать существующие ID"],
    ["目标服务端主机（可选）", "Target Server Host (Optional)", "Хост сервера (необязательно)"],
    ["留空则使用 E 文件中的地址", "Leave blank to use address in E-file", "Пусто — использовать адрес из E-файла"],
    ["确认覆盖导入", "Confirm Overwrite Import", "Подтвердить перезапись"],
    ["确认覆盖", "Overwrite", "Перезаписать"],
    ["上一页", "Prev", "Назад"],
    ["下一页", "Next", "Далее"],
    ["更早记录", "Older", "Ранее"],
    ["加载更早记录", "Load Older", "Загрузить ранее"],
    ["较早一批", "Older Batch", "Ранее"],
    ["较新一批", "Newer Batch", "Новее"],
    ["查看最新", "Latest", "Последние"],
    ["从最早读取", "From Oldest", "С начала"],
    ["继续读取", "Load More", "Ещё"],
    ["回到最新", "Back to Latest", "К новым"],
    ["显示筛选", "Show Filters", "Фильтры"],
    ["隐藏筛选", "Hide Filters", "Скрыть фильтры"],
    ["跟随最新", "Follow Live", "Следить"],
    ["自动刷新", "Auto Refresh", "Автообновление"],
    ["自动换行", "Wrap Lines", "Перенос строк"],
    ["全部", "All", "Все"],
    ["全部 RTU", "All RTUs", "Все RTU"],
    ["全部通道", "All Channels", "Все каналы"],
    ["全部通信通道", "All Comm Channels", "Все каналы связи"],
    ["全部转发通道", "All Forward Channels", "Все каналы ретр."],
    ["全部文件", "All Files", "Все файлы"],
    ["全部方向", "All Directions", "Все направления"],
    ["全部类型", "All Types", "Все типы"],
    ["全部状态", "All States", "Все статусы"],
    ["全部进程", "All Processes", "Все процессы"],
    ["全部字段", "All Fields", "Все поля"],
    ["常用字段", "Common Fields", "Основные поля"],
    ["当前文件", "Current File", "Текущий файл"],
    ["全部匹配文件", "All Matching", "Все файлы"],
    ["新增测点", "Add Point", "Добавить точку"],
    ["新增记录", "Add Record", "Добавить запись"],
    ["＋ 新增记录", "+ Add Record", "+ Добавить запись"],
    ["＋ 新建 RTU", "+ New RTU", "+ Новый RTU"],
    ["＋ 新建通道", "+ New Channel", "+ Новый канал"],
    ["新建通道", "New Channel", "Новый канал"],
    ["编辑通道", "Edit Channel", "Изменить канал"],
    ["编辑记录", "Edit Record", "Изменить запись"],
    ["编辑四遥点", "Edit Point", "Изменить точку"],
    ["编辑规约参数", "Edit Protocol Params", "Параметры протокола"],
    ["批量加入", "Batch Add", "Пакетно"],
    ["批量新增点映射", "Batch Add Mappings", "Пакетное добавление"],
    ["新增设备", "Add Device", "Добавить устр."],
    ["导入设备模型", "Import Model", "Импорт модели"],
    ["确认导入设备模型", "Confirm Model Import", "Подтвердить импорт"],
    ["新增属性映射", "Add Mapping", "Добавить связь"],
    ["新增量测关联", "Add Mapping", "Добавить связь"],
    ["编辑量测关联", "Edit Mapping", "Изменить связь"],
    ["确认删除量测映射", "Delete Mapping", "Удалить связь"],
    ["采集一次", "Collect Once", "Опрос"],
    ["立即采集", "Collect Now", "Опросить"],
    ["读取一次", "Read Once", "Прочитать"],
    ["启动采集", "Start Collector", "Пуск сбора"],
    ["停止采集", "Stop Collector", "Стоп сбора"],
    ["保存周期", "Save Interval", "Сохранить"],
    ["保存参数", "Save Params", "Сохранить"],
    ["撤销修改", "Discard", "Отменить"],
    ["批量设置", "Bulk Edit", "Пакетно"],
    ["批量设置量测参数", "Bulk Edit Measurement Params", "Пакетная настройка"],
    ["加入待保存修改", "Stage Changes", "В черновик"],
    ["配置回采关联", "Feedback Rules", "Правила ОС"],
    ["命令回采关联", "Command Feedback Rules", "Правила обратной связи"],
    ["回采关联", "Feedback", "Обратная связь"],
    ["查看", "View", "Открыть"],
    ["查看与配置", "View & Config", "Просмотр и настройка"],
    ["打开测试", "Open Test", "Открыть тест"],
    ["详情", "Details", "Детали"],
    ["完整记录", "Full Record", "Полная запись"],
    ["查看完整记录", "View Full Record", "Полная запись"],
    ["查看通道", "Channels", "Каналы"],
    ["表结构", "Schema", "Схема"],
    ["下发", "Send", "Отправить"],
    ["下发指令", "Send Command", "Отправить команду"],
    ["更新", "Update", "Обновить"],
    ["发送", "Send", "Отправить"],
    ["发送帧", "Send Frame", "Отправить кадр"],
    ["发送 CAN 报文", "Send CAN Frame", "Отправить кадр CAN"],
    ["全量更新", "Full Refresh", "Полное обновление"],
    ["人工核对", "Manual Review", "Ручная проверка"],
    ["记录人工核对", "Record Review", "Записать проверку"],
    ["详情 / 结案", "Details / Resolve", "Детали / Закрыть"],
    ["人工结案", "Manual Resolve", "Ручное закрытие"],
    ["指令详情与结案", "Command Details & Resolve", "Детали и закрытие"],
    ["运行参数与日志保留", "Runtime & Log Retention", "Параметры и хранение логов"],
    ["线程启动间隔和日志文件保留时间", "Startup Interval & Log Retention", "Интервал запуска и хранение логов"],
    ["TCP 指令服务配置", "TCP Command Server Config", "Настройка TCP-сервера команд"],
    ["查找测点", "Find Point", "Найти точку"],
    ["查找命令点", "Find Command Point", "Найти точку команды"],
    ["查找回采点", "Find Feedback Point", "Найти точку ОС"],
    ["选择", "Select", "Выбрать"],
    ["请选择", "Select…", "Выберите…"],
    ["请选择 RTU", "Select RTU", "Выберите RTU"],
    ["请选择通道", "Select Channel", "Выберите канал"],
    ["请选择日志文件", "Select Log File", "Выберите файл журнала"],
    ["关联日志 ↗", "Logs ↗", "Журнал ↗"],
    ["日志↗", "Logs ↗", "Лог ↗"],
    ["日志", "Logs", "Журнал"],
    ["四遥", "Points", "Точки"],
    ["RTU参数", "RTU Params", "Параметры RTU"],
    ["通信", "Comm", "Связь"],
    ["进程", "Process", "Процесс"],
    ["绑定测点后配置", "Bind Point First", "Сначала привяжите точку"],
    ["查看量测 →", "View Values →", "Измерения →"],

    // ==================== 进程监控 / 通信监控 KPI 与表头 ====================
    ["主进程", "Main Process", "Главный процесс"],
    ["数据库写进程", "DB Writer Process", "Процесс записи БД"],
    ["TCP指令服务进程", "TCP Command Server", "TCP-сервер команд"],
    ["登记进程", "Registered", "Всего процессов"],
    ["进程在线", "Online", "В сети"],
    ["进程异常", "Faulted", "Сбои"],
    ["已选调试", "Debug", "Отладка"],
    ["RTU 总数", "Total RTUs", "Всего RTU"],
    ["线程运行中", "Running Threads", "Активных потоков"],
    ["线程错误", "Thread Errors", "Ошибок потоков"],
    ["参与自动通信", "Auto Comm", "Автосвязь"],
    ["独立调试 RTU", "Debug RTU", "Отладка RTU"],
    ["参与一键启动", "Include in Start All", "В общий запуск"],
    ["运行进程", "Processes", "Процессы"],
    ["RTU 通信线程", "RTU Comm Threads", "Потоки связи RTU"],
    ["进程 / 一键启动", "Process / Auto-Start", "Процесс / Автозапуск"],
    ["状态 / 心跳", "Status / Heartbeat", "Статус / Пульс"],
    ["PID / 父 PID", "PID / Parent PID", "PID / Родит. PID"],
    ["启动 / 停止", "Start / Stop", "Запуск / Стоп"],
    ["运行信息", "Runtime Info", "Сведения"],
    ["操作", "Actions", "Действия"],
    ["RTU / 名称", "RTU / Name", "RTU / Имя"],
    ["通道 / 规约", "Channel / Protocol", "Канал / Протокол"],
    ["IP 地址及端口", "IP Address & Port", "IP-адрес и порт"],
    ["自动通信", "Auto Comm", "Автосвязь"],
    ["线程状态", "Thread State", "Поток"],
    ["连接状态", "Connection", "Связь"],
    ["线程 ID", "Thread ID", "ID потока"],
    ["收 / 发 / 错", "RX / TX / Err", "Пр / Прд / Ош"],
    ["收 / 发 / 错 / 重连", "RX / TX / Err / Reconn", "Пр / Прд / Ош / Переп"],
    ["收/发/错/重连", "RX / TX / Err / Reconn", "Пр / Прд / Ош / Переп"],
    ["收 / 发报文", "RX / TX Frames", "Кадры Пр / Прд"],
    ["收 / 发字节", "RX / TX Bytes", "Байты Пр / Прд"],
    ["接收 / 发送", "RX / TX", "Приём / Передача"],
    ["最近心跳 / 采样", "Heartbeat / Sample", "Пульс / Опрос"],
    ["心跳 / 采样", "Heartbeat / Sample", "Пульс / Опрос"],
    ["诊断 / 错误信息", "Diagnostics / Error", "Диагностика / Ошибка"],
    ["诊断 / 最近错误", "Diagnostics / Last Error", "Диагностика / Ошибка"],
    ["诊断 / 错误", "Diagnostics / Error", "Диагностика / Ошибка"],
    ["最近错误", "Last Error", "Последняя ошибка"],
    ["诊断", "Diagnostics", "Диагностика"],
    ["心跳", "Heartbeat", "Пульс"],
    ["启动时间", "Started", "Запуск"],
    ["停止时间", "Stopped", "Стоп"],
    ["刷新时间", "Refreshed", "Обновлено"],
    ["采样时间", "Sampled", "Время опроса"],
    ["采集时间", "Collected", "Время сбора"],
    ["源时间", "Source Time", "Время источника"],
    ["源时间 UTC", "Source Time (UTC)", "Время ист. (UTC)"],
    ["接收/记录时间 UTC", "Received / Logged (UTC)", "Приём / Запись (UTC)"],
    ["确认保存时间 UTC", "Confirmed (UTC)", "Подтверждено (UTC)"],
    ["指令接收时间", "Received At", "Время приёма"],
    ["接入 / 断开时间", "Opened / Closed", "Открыто / Закрыто"],
    ["接入时间", "Opened", "Открыто"],
    ["断开时间", "Closed", "Закрыто"],
    ["完成时间", "Completed", "Завершено"],
    ["开始时间", "Start Time", "Начало"],
    ["进程号", "PID", "PID"],
    ["退出码", "Exit Code", "Код выхода"],
    ["启动", "Start", "Пуск"],
    ["线程启动间隔", "Thread Start Interval", "Интервал запуска"],
    ["日志保留", "Log Retention", "Хранение логов"],
    ["日志保留小时", "Log Retention (h)", "Хранение логов (ч)"],
    ["小时", "hours", "ч"],
    ["秒", "s", "с"],
    ["监听地址", "Bind Host", "Адрес прослуш."],
    ["监听端口", "Bind Port", "Порт прослуш."],
    ["服务监听地址", "Service Listen Address", "Адрес службы"],
    ["绑定地址", "Bind Address", "Адрес привязки"],
    ["认证令牌", "Auth Token", "Токен"],
    ["远端主机", "Remote Host", "Удалённый хост"],
    ["远端端口", "Remote Port", "Удалённый порт"],
    ["端口", "Port", "Порт"],
    ["UDP 端口", "UDP Port", "Порт UDP"],
    ["最大连接数", "Max Connections", "Макс. подключений"],
    ["连接数", "Connections", "Подключения"],
    ["连接超时", "Connect Timeout", "Таймаут соед."],
    ["响应超时", "Response Timeout", "Таймаут ответа"],
    ["接收超时", "Receive Timeout", "Таймаут приёма"],
    ["扫描周期", "Scan Interval", "Период опроса"],
    ["周期（毫秒）", "Interval (ms)", "Период (мс)"],
    ["采集周期（秒）", "Poll Interval (s)", "Период сбора (с)"],
    ["最长留存（分钟）", "Max Retention (min)", "Хранение (мин)"],
    ["超时阈值（秒）", "Timeout (s)", "Таймаут (с)"],
    ["重试次数", "Retries", "Повторы"],
    ["保持连接", "Keep-Alive", "Удерживать связь"],
    ["保存报文", "Record Packets", "Запись кадров"],
    ["报文保存", "Packet Recording", "Запись кадров"],
    ["报文测试", "Packet Test", "Тест кадров"],
    ["模拟模式", "Simulation Mode", "Режим симуляции"],
    ["工作模式", "Work Mode", "Режим работы"],
    ["通信通道进程", "Comm Channel Processes", "Процессы каналов связи"],
    ["转发通道进程", "Forwarding Processes", "Процессы ретрансляции"],
    ["通道列表", "Channels", "Список каналов"],
    ["通道详情", "Channel Details", "Детали канала"],
    ["通道与测点", "Channels & Points", "Каналы и точки"],
    ["通道参数", "Channel Params", "Параметры канала"],
    ["通道号", "Channel ID", "№ канала"],
    ["通道编号", "Channel ID", "№ канала"],
    ["通道类型", "Channel Type", "Тип канала"],
    ["通道标识", "Channel Key", "Идент. канала"],
    ["通道", "Channel", "Канал"],
    ["通信通道", "Comm Channel", "Канал связи"],
    ["转发通道", "Forward Channel", "Канал ретрансляции"],
    ["转发通道名称", "Forward Channel Name", "Имя канала ретр."],
    ["当前通道", "Current Channel", "Текущий канал"],
    ["当前关联通道", "Linked Channel", "Связанный канал"],
    ["通道 / RTU", "Channel / RTU", "Канал / RTU"],
    ["通道 / RTU 名称", "Channel / RTU Name", "Канал / Имя RTU"],
    ["通道 / 快照", "Channel / Snapshot", "Канал / Снимок"],
    ["服务 / 规约", "Service / Protocol", "Служба / Протокол"],
    ["服务 / 通道", "Service / Channel", "Служба / Канал"],
    ["服务状态", "Service Status", "Статус службы"],
    ["规约服务状态", "Protocol Services", "Статус служб"],
    ["规约", "Protocol", "Протокол"],
    ["规约类型", "Protocol Type", "Тип протокола"],
    ["规约阶段", "Protocol Stage", "Этап протокола"],
    ["通信状态", "Comm Status", "Статус связи"],
    ["运行状态", "Runtime State", "Состояние"],
    ["服务", "Service", "Служба"],
    ["主站", "Master", "Мастер"],
    ["服务端", "Server", "Сервер"],
    ["主站测试", "Master Test", "Тест мастера"],
    ["服务端测试", "Server Test", "Тест сервера"],
    ["服务端监听配置", "Server Listen Config", "Настройка сервера"],
    ["服务端串口配置", "Server Serial Config", "Настройка COM-порта"],
    ["CAN 主站", "CAN Master", "CAN Мастер"],
    ["CAN 总线主站", "CAN Bus Master", "CAN-шина Мастер"],
    ["CAN 服务端", "CAN Server", "CAN Сервер"],
    ["CAN 通信", "CAN Comm", "CAN Связь"],
    ["CAN 通信主站", "CAN Master", "CAN Мастер"],
    ["CAN 通道配置", "CAN Channel Config", "Настройка канала CAN"],
    ["CAN 服务端配置", "CAN Server Config", "Настройка сервера CAN"],
    ["IEC104 通道配置", "IEC104 Channel Config", "Настройка канала IEC104"],
    ["IEC104 四遥", "IEC104 Points", "Точки IEC104"],
    ["IEC104 遥信事件", "IEC104 Binary Events", "События ТС IEC104"],
    ["IEC 60870-5-104 测试服务", "IEC 60870-5-104 Test Service", "Тестовый сервис IEC 60870-5-104"],
    ["Modbus-TCP 主站", "Modbus-TCP Master", "Modbus-TCP Мастер"],
    ["Modbus-TCP 服务端", "Modbus-TCP Server", "Modbus-TCP Сервер"],
    ["Modbus-TCP 通信", "Modbus-TCP Comm", "Modbus-TCP Связь"],
    ["Modbus-TCP 通道配置", "Modbus-TCP Channel Config", "Канал Modbus-TCP"],
    ["Modbus-RTU 主站", "Modbus-RTU Master", "Modbus-RTU Мастер"],
    ["Modbus-RTU 服务端", "Modbus-RTU Server", "Modbus-RTU Сервер"],
    ["Modbus-RTU 通信", "Modbus-RTU Comm", "Modbus-RTU Связь"],
    ["Modbus-RTU 通道配置", "Modbus-RTU Channel Config", "Канал Modbus-RTU"],
    ["Modbus RTU 主站", "Modbus RTU Master", "Modbus RTU Мастер"],
    ["Modbus RTU 从站", "Modbus RTU Slave", "Modbus RTU Слейв"],
    ["Modbus TCP 主站", "Modbus TCP Master", "Modbus TCP Мастер"],
    ["Modbus TCP 从站", "Modbus TCP Slave", "Modbus TCP Слейв"],
    ["BACnet/IP 服务端", "BACnet/IP Server", "BACnet/IP Сервер"],
    ["BACnet/IP 服务端配置", "BACnet/IP Server Config", "Настройка BACnet/IP"],
    ["BACnet 服务端", "BACnet Server", "BACnet Сервер"],
    ["OPC UA 服务端", "OPC UA Server", "OPC UA Сервер"],
    ["OPC UA 服务端配置", "OPC UA Server Config", "Настройка OPC UA"],
    ["串口", "Serial Port", "COM-порт"],
    ["波特率", "Baud Rate", "Скорость (бод)"],
    ["数据位", "Data Bits", "Биты данных"],
    ["停止位", "Stop Bits", "Стоп-биты"],
    ["校验", "Parity", "Чётность"],
    ["校验方式", "Parity", "Чётность"],
    ["从站地址", "Slave Address", "Адрес ведомого"],
    ["接口", "Interface", "Интерфейс"],
    ["接口类型", "Interface Type", "Тип интерфейса"],
    ["仲裁波特率", "Arbitration Bitrate", "Битрейт арбитража"],
    ["仲裁段波特率", "Arbitration Bitrate", "Битрейт арбитража"],
    ["数据波特率", "Data Bitrate", "Битрейт данных"],
    ["数据段波特率", "Data Bitrate", "Битрейт данных"],
    ["仲裁 ID", "Arbitration ID", "ID арбитража"],
    ["帧 ID", "Frame ID", "ID кадра"],
    ["请求帧 ID", "Request Frame ID", "ID кадра запроса"],
    ["应答帧 ID", "Response Frame ID", "ID кадра ответа"],
    ["应答数据", "Response Data", "Данные ответа"],
    ["扩展帧", "Extended Frame", "Расширенный кадр"],
    ["默认扩展帧", "Default Extended Frame", "Расш. кадр по умолч."],
    ["接收自身报文", "Receive Own Messages", "Приём своих кадров"],
    ["数据 HEX", "Data (HEX)", "Данные HEX"],
    ["数据类型", "Data Type", "Тип данных"],
    ["字节序", "Byte Order", "Порядок байт"],
    ["字序", "Word Order", "Порядок слов"],
    ["命名空间 URI", "Namespace URI", "URI пространства имён"],
    ["Endpoint 路径", "Endpoint Path", "Путь Endpoint"],
    ["信息体地址（IOA）", "Information Object Addr (IOA)", "Адрес IOA"],
    ["类型标识", "Type ID", "Идентификатор типа"],
    ["IEC 类型号", "IEC Type ID", "Тип IEC"],
    ["地址基准", "Address Base", "База адреса"],
    ["发送窗口 k", "Send Window k", "Окно передачи k"],
    ["接收确认窗口 w", "Ack Window w", "Окно подтв. w"],
    ["确认超时 t1(s)", "Ack Timeout t1 (s)", "Таймаут подтв. t1 (с)"],
    ["延迟确认 t2(s)", "Delayed Ack t2 (s)", "Задержка подтв. t2 (с)"],
    ["空闲测试 t3(s)", "Idle Test t3 (s)", "Тест простоя t3 (с)"],
    ["全量上送周期(ms)", "Full Sync Period (ms)", "Цикл передачи (мс)"],
    ["读取周期(ms)", "Read Period (ms)", "Период чтения (мс)"],
    ["ASDU 长度阈值", "ASDU Length Limit", "Макс. длина ASDU"],

    // ==================== 四遥、设备量测与实时曲线 ====================
    ["遥测 YC", "Analog (YC)", "ТИ (YC)"],
    ["遥信 YX", "Binary (YX)", "ТС (YX)"],
    ["遥控 YK", "Control (YK)", "ТУ (YK)"],
    ["遥调 YT", "Setpoint (YT)", "ТР (YT)"],
    ["遥测（YC）", "Analog (YC)", "ТИ (YC)"],
    ["遥信（YX）", "Binary (YX)", "ТС (YX)"],
    ["遥控（YK）", "Control (YK)", "ТУ (YK)"],
    ["遥调（YT）", "Setpoint (YT)", "ТР (YT)"],
    ["遥测", "Analog", "ТИ"],
    ["遥信", "Binary", "ТС"],
    ["遥控", "Control", "ТУ"],
    ["遥调", "Setpoint", "ТР"],
    ["遥测点表", "Analog Points", "Таблица ТИ"],
    ["遥信点表", "Binary Points", "Таблица ТС"],
    ["遥控点表", "Control Points", "Таблица ТУ"],
    ["遥调点表", "Setpoint Points", "Таблица ТР"],
    ["遥控下发", "Send Control (YK)", "Команда ТУ"],
    ["遥调下发", "Send Setpoint (YT)", "Уставка ТР"],
    ["遥调设定值", "Setpoint Value", "Значение уставки"],
    ["遥控 → 遥信", "Control → Binary", "ТУ → ТС"],
    ["遥调 → 遥测", "Setpoint → Analog", "ТР → ТИ"],
    ["四遥定义与实时值", "Points & Live Values", "Точки ТМ/ТУ и значения"],
    ["四遥点定义与实时值", "Points & Live Values", "Точки ТМ/ТУ и значения"],
    ["四遥测点映射", "Point Mappings", "Привязка точек ТМ/ТУ"],
    ["四遥点数", "Point Count", "Кол-во точек"],
    ["点表映射", "Point Mappings", "Привязка точек"],
    ["点映射", "Point Mapping", "Привязка точки"],
    ["数据库点定义", "DB Point Definitions", "Определения точек БД"],
    ["RTU 编号", "RTU ID", "№ RTU"],
    ["RTU 名称", "RTU Name", "Имя RTU"],
    ["RTU / 点号", "RTU / Point", "RTU / Точка"],
    ["RTU / 点", "RTU / Point", "RTU / Точка"],
    ["RTU / 点名", "RTU / Point Name", "RTU / Имя точки"],
    ["RTU / 通道", "RTU / Channel", "RTU / Канал"],
    ["RTU 与通道", "RTU & Channel", "RTU и канал"],
    ["RTU 参数", "RTU Params", "Параметры RTU"],
    ["点号", "Point No", "№ точки"],
    ["点数", "Points", "Точек"],
    ["测点", "Point", "Точка"],
    ["测点名称", "Point Name", "Имя точки"],
    ["点类型", "Point Kind", "Тип точки"],
    ["转发点号", "Forward Point", "Точка ретр."],
    ["转发类型", "Forward Kind", "Тип ретр."],
    ["源 RTU", "Source RTU", "Исх. RTU"],
    ["源点号", "Source Point", "Исх. точка"],
    ["源 SCADA 测点", "Source SCADA Point", "Исходная точка SCADA"],
    ["名称", "Name", "Имя"],
    ["中文名称", "Display Name", "Название"],
    ["编号", "ID", "№"],
    ["序号", "Seq", "№"],
    ["类型", "Type", "Тип"],
    ["状态", "Status", "Статус"],
    ["值", "Value", "Значение"],
    ["当前值", "Current Value", "Текущее"],
    ["实时值", "Live Value", "Текущее"],
    ["最近值", "Latest Value", "Последнее"],
    ["前次值", "Previous Value", "Предыдущее"],
    ["下发值", "Command Value", "Значение команды"],
    ["目标值", "Target Value", "Целевое значение"],
    ["新值", "New Value", "Новое значение"],
    ["命令值", "Command Value", "Значение"],
    ["品质", "Quality", "Качество"],
    ["质量", "Quality", "Качество"],
    ["原始状态", "Raw Status", "Исх. статус"],
    ["单位", "Unit", "Ед. изм."],
    ["比例", "Scale", "Коэфф."],
    ["偏移", "Offset", "Смещение"],
    ["权重", "Weight", "Вес"],
    ["保持原值", "Keep Existing", "Оставить прежнее"],
    ["曲线", "Trend", "График"],
    ["实时曲线", "Live Trends", "Графики реального времени"],
    ["查看曲线", "View Trend", "График"],
    ["实时曲线菜单", "Trend Menu", "Меню графика"],
    ["已选曲线图例", "Selected Series Legend", "Легенда кривых"],
    ["已选测点实时值双轴曲线", "Dual-Axis Live Point Trend", "Двухосевой график"],
    ["刷新周期（秒）", "Refresh (s)", "Период (с)"],
    ["采样周期（秒）", "Sample Interval (s)", "Период выборки (с)"],
    ["后台留存（点数）", "Retention (pts)", "Хранение (точек)"],
    ["后台保留（分钟）", "Retention (min)", "Хранение (мин)"],
    ["后台采样周期", "Sample Interval", "Период опроса"],
    ["时间区间", "Time Range", "Интервал"],
    ["窗口（分钟）", "Window (min)", "Окно (мин)"],
    ["对齐步长", "Align Step", "Шаг сетки"],
    ["纵轴设置", "Y-Axis Settings", "Оси Y"],
    ["纵轴设置…", "Y-Axis Settings…", "Оси Y…"],
    ["曲线设置", "Series Settings", "Настройка кривых"],
    ["曲线设置…", "Series Settings…", "Настройка кривых…"],
    ["重置视图", "Reset View", "Сбросить вид"],
    ["放大", "Zoom In", "Увеличить"],
    ["缩小", "Zoom Out", "Уменьшить"],
    ["重置", "Reset", "Сброс"],
    ["放大时间窗口", "Zoom In Time Window", "Увеличить масштаб"],
    ["缩小时间窗口", "Zoom Out Time Window", "Уменьшить масштаб"],
    ["重置为跟随当前 10 分钟窗口", "Reset to 10-min Rolling Window", "Сброс к 10-мин окну"],
    ["导出当前时段采样数据为 CSV", "Export Current Range as CSV", "Экспорт в CSV"],
    ["跟随当前时刻", "Rolling", "Скользящее окно"],
    ["固定起止", "Fixed Range", "Интервал"],
    ["自动范围", "Auto", "Авто"],
    ["自定义范围", "Manual", "Вручную"],
    ["自动", "Auto", "Авто"],
    ["自定义", "Custom", "Вручную"],
    ["左轴", "Left Axis", "Левая ось"],
    ["右轴", "Right Axis", "Правая ось"],
    ["左", "Left", "Лев."],
    ["右", "Right", "Прав."],
    ["下限", "Min", "Мин"],
    ["上限", "Max", "Макс"],
    ["最小", "Min", "Мин"],
    ["最大", "Max", "Макс"],
    ["刻度间隔", "Tick Step", "Шаг делений"],
    ["坐标轴", "Axis", "Ось"],
    ["颜色", "Color", "Цвет"],
    ["线宽", "Width", "Толщина"],
    ["隐藏此曲线", "Hide Series", "Скрыть кривую"],
    ["显示此曲线", "Show Series", "Показать кривую"],
    ["移除此曲线", "Remove Series", "Удалить кривую"],
    ["已隐藏", "Hidden", "Скрыто"],
    ["显示", "Visible", "Видно"],
    ["当前采样点", "Active Trend Points", "Активные точки тренда"],
    ["采样点列表", "Trend Points", "Список точек тренда"],
    ["设备", "Device", "Устройство"],
    ["设备 ID", "Device ID", "ID устройства"],
    ["设备名", "Device Name", "Имя устройства"],
    ["设备名称", "Device Name", "Имя устройства"],
    ["设备类型", "Device Type", "Тип устройства"],
    ["设备表", "Device Table", "Таблица устройств"],
    ["设备数", "Devices", "Устройств"],
    ["全部设备", "All Devices", "Все устройства"],
    ["全部设备表", "All Tables", "Все таблицы"],
    ["量测", "Measurement", "Измерение"],
    ["量测属性", "Measurement", "Атрибут"],
    ["属性名", "Attribute", "Атрибут"],
    ["属性名称", "Attribute Name", "Имя атрибута"],
    ["属性数", "Attributes", "Атрибутов"],
    ["属性映射", "Mappings", "Привязки"],
    ["采集映射", "Mappings", "Привязки"],
    ["采集批次", "Batches", "Пакеты сбора"],
    ["定义修改", "Config Edits", "Изменения"],
    ["可用量测", "Valid Values", "Доступные"],
    ["可用数", "Valid", "Доступно"],
    ["量测可用状态", "Availability", "Доступность"],
    ["目标设备属性", "Target Device Attribute", "Целевой атрибут"],
    ["目标设备量测", "Target Measurement", "Целевое измерение"],
    ["启用采集映射", "Enable Mapping", "Включить привязку"],
    ["采集映射启用", "Mapping Enabled", "Привязка вкл."],
    ["映射状态", "Mapping State", "Статус привязки"],
    ["映射停用", "Mapping Disabled", "Привязка откл."],
    ["禁用量测", "Disable Measurement", "Отключить измерение"],
    ["禁用量测（notuse）", "Disable (notuse)", "Отключить (notuse)"],
    ["量测禁用", "Disabled", "Отключено"],
    ["量测权重", "Weight", "Вес"],
    ["仅不可用", "Unavailable Only", "Только недоступные"],
    ["仅看待保存", "Unsaved Only", "Только изменённые"],
    ["全选当前显示的可配置量测", "Select All Visible Configurable", "Выбрать все видимые"],
    ["选择当前显示的可配置量测", "Select Visible Configurable", "Выбрать видимые"],

    // ==================== 日志浏览器、SOE、诊断与指令追踪 ====================
    ["文件过滤", "File Filter", "Фильтр файлов"],
    ["日志文件目录", "Log Files", "Файлы журналов"],
    ["日志文件列表", "Log Files", "Список журналов"],
    ["年 / 月 / 日 / 小时", "Y / M / D / H", "Г / М / Д / Ч"],
    ["范围", "Scope", "Область"],
    ["方向", "Direction", "Направление"],
    ["类型", "Level", "Тип"],
    ["报文通道号", "Channel", "Канал"],
    ["关键字", "Keyword", "Поиск"],
    ["开始", "Start", "Начало"],
    ["结束", "End", "Конец"],
    ["起始", "Start", "Начало"],
    ["每批", "Batch", "Порция"],
    ["每页", "Page Size", "На стр."],
    ["日志进程", "Log Process", "Процесс"],
    ["文件名", "Filename", "Имя файла"],
    ["内容", "Content", "Содержимое"],
    ["原始报文", "Raw Packet", "Исходный кадр"],
    ["报文", "Packet", "Кадр"],
    ["交互", "Interaction", "Событие"],
    ["交互内容", "Payload", "Содержимое"],
    ["接收 RX", "RX", "Приём RX"],
    ["发送 TX", "TX", "Передача TX"],
    ["从左侧目录选择文件，或检索全部文件", "Select a file on the left or search across all files", "Выберите файл слева или выполните поиск по всем"],
    ["已到起点", "Reached Start", "Начало файла"],
    ["还有更早日志", "Older Logs Available", "Есть более ранние"],
    ["跨文件检索 · 按文件小时由新到旧分批读取", "Cross-file search · newest to oldest by hour", "Поиск по файлам · от новых к старым"],
    ["本批无匹配日志", "No matching entries in this batch", "В этой порции совпадений нет"],
    ["本批扫描范围内没有匹配记录，可继续查看较早一批", "No match in this batch; load an older batch to continue", "Совпадений нет; загрузите более раннюю порцию"],
    ["SOE 事件顺序记录", "SOE Sequence of Events", "Журнал событий SOE"],
    ["SOE 连接进度", "SOE Consumer Progress", "Прогресс потребителей SOE"],
    ["消费者", "Consumer", "Потребитель"],
    ["已确认事件序号", "Acked Event Seq", "Подтв. № события"],
    ["已确认的转发进度", "Confirmed Progress", "Подтверждённый прогресс"],
    ["最后转发", "Last Forwarded", "Последняя отправка"],
    ["时间 / RTU", "Time / RTU", "Время / RTU"],
    ["时间 / 通道 / 点", "Time / Channel / Point", "Время / Канал / Точка"],
    ["类型 / COT", "Type / COT", "Тип / COT"],
    ["时间标志", "Time Flags", "Флаги времени"],
    ["时间标签", "Time Tag", "Метка времени"],
    ["CP56 原始字节", "Raw CP56 Bytes", "Сырые байты CP56"],
    ["无 CP56 标签", "No CP56 Tag", "Без метки CP56"],
    ["夏令时", "DST", "Летнее время"],
    ["分段耗时与配置检查", "Stage Latency & Config Checks", "Задержки этапов и проверки"],
    ["配置检查", "Config Checks", "Проверка конфигурации"],
    ["数据库等待与 WAL", "DB Wait & WAL", "Ожидание БД и WAL"],
    ["慢写库批次", "Slow Write Batches", "Медленные пакеты записи"],
    ["转发显示状态写库", "Forwarding Display Writes", "Запись статусов ретр."],
    ["转发指令入库诊断", "Forwarding Command Writes", "Запись команд ретр."],
    ["Modbus 请求调度", "Modbus Request Scheduler", "Планировщик Modbus"],
    ["阶段", "Stage", "Этап"],
    ["阶段 / 确认范围", "Stage / Scope", "Этап / Область"],
    ["累计样本 / 窗口", "Samples / Window", "Выборок / Окно"],
    ["最新 ms", "Last (ms)", "Посл. (мс)"],
    ["总耗时 ms", "Total (ms)", "Всего (мс)"],
    ["排队 ms", "Queue (ms)", "Очередь (мс)"],
    ["执行 ms", "Exec (ms)", "Выполн. (мс)"],
    ["连接 ms", "Conn (ms)", "Соед. (мс)"],
    ["写锁 ms", "Lock (ms)", "Блок. (мс)"],
    ["提交 ms", "Commit (ms)", "Коммит (мс)"],
    ["写锁 / 退避 ms", "Lock / Backoff (ms)", "Блок. / Ожид. (мс)"],
    ["SQL / 提交 ms", "SQL / Commit (ms)", "SQL / Коммит (мс)"],
    ["校验 / 更新 ms", "Valid / Apply (ms)", "Пров. / Прим. (мс)"],
    ["入队至提交 ms", "Enqueue→Commit (ms)", "Очередь→Коммит (мс)"],
    ["回执日志 ms", "Receipt Log (ms)", "Журнал квит. (мс)"],
    ["响应提交 ms", "Resp Submit (ms)", "Отправка отв. (мс)"],
    ["消息 / 更新", "Msgs / Updates", "Сообщ. / Обновл."],
    ["待保存点 / 等待 ms", "Pending / Wait (ms)", "Ожидает / Зад. (мс)"],
    ["已保存批次 / 点次", "Saved Batches / Rows", "Пакеты / Строки"],
    ["失败 / 锁冲突", "Failures / Locks", "Сбои / Блокировки"],
    ["未确认日志条数", "Unconfirmed Logs", "Неподтв. записи"],
    ["事务号 / 站号 / 功能码", "TxID / Unit / Func", "Транз. / Узел / Функц."],
    ["异常 / 连接", "Exception / Conn", "Искл. / Связь"],
    ["快照", "Snapshot", "Снимок"],
    ["遥控 / 遥调指令追踪", "Control / Setpoint Command Traces", "Трассировка команд ТУ / ТР"],
    ["命令编号", "Command ID", "ID команды"],
    ["命令类型", "Kind", "Тип команды"],
    ["命令 RTU", "Cmd RTU", "RTU команды"],
    ["命令点", "Cmd Point", "Точка команды"],
    ["命令方式", "Cmd Mode", "Режим команды"],
    ["回采 RTU", "Feedback RTU", "RTU ОС"],
    ["回采点", "Feedback Point", "Точка ОС"],
    ["回采状态", "Feedback", "Обратная связь"],
    ["回采 / 质量", "Feedback / Quality", "ОС / Качество"],
    ["回采 / 核对 / 结案", "Feedback / Review / Resolve", "ОС / Проверка / Закрытие"],
    ["回采超时（毫秒）", "Feedback Timeout (ms)", "Таймаут ОС (мс)"],
    ["允许绝对偏差", "Allowed Tolerance", "Допуск отклонения"],
    ["预期 / 偏差", "Expected / Diff", "Ожид. / Откл."],
    ["入库 / 接收", "Queued / Received", "В БД / Принято"],
    ["结果 / 失败阶段", "Result / Failed Stage", "Итог / Этап сбоя"],
    ["核对结论", "Review Result", "Итог проверки"],
    ["核对依据", "Review Notes", "Основание"],
    ["操作人", "Operator", "Оператор"],
    ["操作人声明", "Operator Confirmation", "Подтверждение оператора"],
    ["现场核实和结案依据", "Field Verification & Resolution Notes", "Основание закрытия"],
    ["现场状态符合预期", "Field State Matches Expected", "Соответствует ожидаемому"],
    ["现场状态不符合预期", "Field State Does Not Match", "Не соответствует ожидаемому"],
    ["人工结案，释放旧命令槽位", "Manual Resolve (Release Slot)", "Ручное закрытие слота"],
    ["我已核实现场，确认只结案并释放槽位，不重发旧命令", "I verified the field state; resolve slot only without resending", "Состояние проверено; закрыть слот без повторной отправки"],
    ["客户端 IP：源端口", "Client IP : Port", "IP клиента : порт"],
    ["最近收发", "Last Activity", "Активность"],
    ["最近交互", "Last Interaction", "Посл. обмен"],
    ["最近批次", "Last Batch", "Посл. пакет"],
    ["批次", "Batch", "Пакет"],
    ["连接编号", "Conn ID", "ID связи"],
    ["连接/客户端", "Conn / Client", "Связь / Клиент"],
    ["修改内容", "Changes", "Изменения"],
    ["协议字段", "Protocol Fields", "Поля протокола"],
    ["字段", "Field", "Поле"],
    ["直接执行", "Direct Execute", "Прямое выполнение"],
    ["选择并执行", "Select & Execute", "Выбор и выполнение"],
    ["选择后执行", "Select & Execute", "Выбор и выполнение"],
    ["关闭 / 0", "Off / 0", "Выкл / 0"],
    ["开启 / 1", "On / 1", "Вкл / 1"],
    ["分/关", "Open / Off", "Откл / 0"],
    ["合/开", "Close / On", "Вкл / 1"],
    ["0 · 分/停", "0 · Open/Stop", "0 · Откл/Стоп"],
    ["1 · 合/启", "1 · Close/Start", "1 · Вкл/Пуск"],
    ["0 · 正常", "0 · Normal", "0 · Норма"],
    ["合并检索最近文件", "Search Recent Files", "Поиск в недавних"],
    ["通信质量异常或数据超时（点击展开/收起）", "Bad quality or stale data (click to toggle)", "Сбой качества или устаревшие данные (нажмите)"],
    ["实时量测", "Live Meas", "Изм."],
    ["固定弹窗", "Pin Popover", "Закрепить"],
    ["取消固定", "Unpin", "Открепить"],
    ["原色画布", "Native Canvas", "Оригинал"],
    ["暗夜融合", "Dark Blend", "Тёмный"],
    ["仅异常/分闸", "Faults / Open", "Сбои / Откл"],
    ["值班控调", "Control Unlocked", "Упр. открыто"],
    ["只读监盘", "Read-Only Lock", "Только просмотр"],
    ["操作审计", "Control Audit", "Аудит команд"],
    ["命令面板", "Command Palette", "Команды"],
    ["运行日报", "Daily Report", "Суточный отчёт"],
    ["导出 CSV", "Export CSV", "Экспорт CSV"],
    ["打印报表", "Print Report", "Печать отчёта"],
    ["自动双轴", "Dual Axis", "Две оси"],
    ["单轴", "Single Axis", "Одна ось"],
    ["归一化 %", "Normalize %", "Норм. %"],
    ["昨日同比", "vs Yesterday", "Сравн. со вчера"],
    ["复位缩放", "Reset Zoom", "Сброс зума"],
    ["拖拽框选放大 · 双击复位", "Drag to zoom · Double-click to reset", "Выделите для зума · Двойной клик сброс"],
    ["检修挂牌", "Maintenance Tag", "Тег ремонта"],
    ["已挂牌", "Tagged", "В ремонте"],
    ["解除挂牌", "Clear Tag", "Снять тег"],
    ["隐藏挂牌", "Hide Tagged", "Скрыть ремонт"],
    ["定位潮流图", "Locate on Flow", "На схеме"],
    ["告警声音", "Alarm Audio", "Звук аварий"],
    ["数据健康", "Data Quality", "Качество данных"],
    ["柴油续航", "Diesel Endurance", "Запас дизеля"],
    ["续航", "Endur.", "Запас"],
    ["氢能往返效率", "H₂ Roundtrip Eff", "КПД цикла H₂"],
    ["氢效", "H₂ Eff", "КПД H₂"],
    ["估算限电", "Est. Curtailment", "Огран. ВИЭ"],
    ["限电", "Curtail", "Огран."],
    ["安全压力区", "Safe Pressure", "Норма давления"],
    ["低压预警", "Low Pressure", "Низкое давл."],
    ["高压预警", "High Pressure", "Высокое давл."],
    ["极端气候保供", "Extreme Weather", "Экстр. погода"],
    ["大风寒潮关注", "Wind/Cold Watch", "Ветер/холод"],
    ["极地气象正常", "Weather Normal", "Погода в норме"],
    ["通信链路拓扑", "Comm Link Topology", "Топология связи"],
    ["SCADA 主站", "SCADA Master", "Мастер SCADA"],
    ["暂无可绘制的日曲线采样数据", "No trend samples available", "Нет данных для построения кривой"],
    ["暂无控调审计记录", "No control audit entries yet", "Записей аудита команд нет"],
    ["暂无检修挂牌设备", "No devices under maintenance", "Нет устройств в ремонте"],
    ["已锁定只读监盘模式，请先切换为「值班控调」后再下发指令", "Read-only lock active. Switch to Control Unlocked before dispatching.", "Включён режим «Только просмотр». Разблокируйте управление."],
    ["快速搜索设备、视图、主题或操作…", "Search devices, views, themes or actions…", "Поиск устройств, разделов, тем или команд…"],
    ["操作人（可选）", "Operator (optional)", "Оператор (опц.)"],
    ["处置备注（可选）", "Resolution note (optional)", "Примечание (опц.)"],
    ["挂牌原因", "Maintenance reason", "Причина ремонта"],
    ["收藏关注", "Pinned / Starred", "Избранное"],
    ["仅看收藏", "Starred Only", "Только избранное"],
    ["选择历史日期", "Select History Date", "Выбрать дату"],
    ["今天", "Today", "Сегодня"],
    ["模型与点表总览", "Model & Point Overview", "Обзор модели и точек"],
    ["模型设备", "Model Devices", "Устройства"],
    ["控调指令点", "Control Points", "Точки ТУ/ТР"],
    ["点表映射覆盖率", "Mapping Coverage", "Покрытие привязок"],
    ["量测实时有效率", "Live Valid Rate", "Доля достоверных"],
    ["设备分类占比", "Device Mix", "Доля по типам"],
    ["设备总量", "Total Devices", "Всего устр."],
    ["设备模型量测与控调引擎枢纽", "Device Measurement & Control Engine Hub", "Ядро сбора и управления scdfe_d"],
    ["源库与诊断", "Source & Diag", "БД и диагн."],
    ["实时采集源", "Live Source DB", "Источник сбора"],
    ["YC / YX 监视", "YC / YX Live", "Мониторинг ТИ/ТС"],
    ["属性映射维护", "Mapping Config", "Настройка привязок"],
    ["全站潮流大屏", "Station Portal", "Портал станции"],
    ["审计流水", "Audit Stream", "Журнал аудита"],
    ["批次与变更记录", "Batches & Edits", "Пакеты и правки"],
    ["采集耗时与有效率曲线", "Poll Latency & Valid Rate Trend", "Кривая задержки и достоверности"],
    ["耗时 ms", "Latency ms", "Задержка мс"],
    ["有效率 %", "Valid %", "Достов. %"],
    ["设备分类台账", "Device Category Ledger", "Сводка по типам"],
    ["全部 →", "All →", "Все →"],
    ["引擎实时流水", "Engine Live Stream", "Поток событий ядра"],
    ["完成时间", "Finished", "Завершено"],
    ["耗时", "Latency", "Задержка"],
    ["有效率", "Valid Rate", "Достоверность"],
    ["有效/绑定", "Valid/Bound", "Дост./Прив."],
    ["有效/总数", "Valid/Total", "Дост./Всего"],
    ["暂无采集批次", "No poll batches yet", "Нет пакетов сбора"],
    ["暂无采集批次样本", "No poll samples yet", "Нет выборок сбора"],
    ["暂无指令流水", "No control logs yet", "Нет записей команд"],
    ["悬浮", "Float", "Плав."],
    ["内嵌", "Dock", "Встр."],
    ["左栏模式", "Sidebar Mode", "Режим панели"],
    ["隐藏左栏", "Hide Sidebar", "Скрыть панель"],
    ["展开左栏", "Show Sidebar", "Показать панель"],
    ["全局写库", "Global DB Writer", "Глобальная запись БД"],

    // ==================== 状态与提示文案 ====================
    ["运行中", "Running", "Работает"],
    ["正在运行", "Running", "Работает"],
    ["运行", "Running", "Работает"],
    ["已停止", "Stopped", "Остановлен"],
    ["停止", "Stopped", "Стоп"],
    ["未启动", "Not Started", "Не запущен"],
    ["等待启动", "Waiting", "Ожидание"],
    ["启动中", "Starting", "Запуск"],
    ["停止中", "Stopping", "Остановка"],
    ["处理中", "Processing", "Обработка"],
    ["采集中", "Collecting", "Сбор…"],
    ["连接中…", "Connecting…", "Подключение…"],
    ["错误", "Error", "Ошибка"],
    ["异常", "Fault", "Сбой"],
    ["警告", "Warning", "Предупреждение"],
    ["降级", "Degraded", "Сбой"],
    ["未知", "Unknown", "Неизвестно"],
    ["正常", "OK", "Норма"],
    ["可用", "Valid", "Норма"],
    ["不可用", "Unavailable", "Недоступно"],
    ["无效", "Invalid", "Недостоверно"],
    ["（无效）", "(Invalid)", "(Недост.)"],
    ["未绑定", "Unbound", "Не привязан"],
    ["已绑定", "Bound", "Привязан"],
    ["未选择", "None", "Не выбрано"],
    ["未配置", "Unconfigured", "Не настроено"],
    ["未命名", "Unnamed", "Без имени"],
    ["未命名 RTU", "Unnamed RTU", "RTU без имени"],
    ["未命名测点", "Unnamed Point", "Точка без имени"],
    ["未标识", "Unlabeled", "Без метки"],
    ["启用", "Enabled", "Вкл"],
    ["停用", "Disabled", "Откл"],
    ["禁用", "Disabled", "Откл"],
    ["开启", "On", "Вкл"],
    ["不保存", "Off", "Не писать"],
    ["自动运行", "Auto", "Авто"],
    ["不适用", "N/A", "Н/Д"],
    ["不限", "Any", "Любой"],
    ["无", "None", "Нет"],
    ["是", "Yes", "Да"],
    ["否", "No", "Нет"],
    ["已连接", "Connected", "Подключено"],
    ["已接入", "Connected", "Подключено"],
    ["已断开", "Disconnected", "Отключено"],
    ["客户端已断开", "Client Disconnected", "Клиент отключён"],
    ["无活动连接", "No active connections", "Нет активных связей"],
    ["已保存", "Saved", "Сохранено"],
    ["未保存", "Unsaved", "Не сохранено"],
    ["已下发", "Sent", "Отправлено"],
    ["待下发", "Pending", "Ожидает"],
    ["未下发", "Not Sent", "Не отправлено"],
    ["已提交", "Submitted", "Отправлено"],
    ["未提交", "Uncommitted", "Не записано"],
    ["已提交待处理", "Committed (Pending)", "Записано (ожидает)"],
    ["已入库待派发", "Queued", "В очереди"],
    ["已开始派发", "Dispatching", "Отправка"],
    ["已开始派发，结果待确认", "Dispatched, awaiting confirmation", "Отправлено, ждёт подтв."],
    ["执行请求已提交", "Execute Sent", "Команда отправлена"],
    ["执行请求已提交，结果待确认", "Execute sent, awaiting confirmation", "Команда отправлена, ждёт подтв."],
    ["选择请求已提交", "Select Sent", "Выбор отправлен"],
    ["选择已确认", "Select Confirmed", "Выбор подтверждён"],
    ["规约已确认", "Protocol Confirmed", "Подтверждено"],
    ["驱动调用完成", "Driver Completed", "Драйвер завершил"],
    ["驱动返回", "Driver Returned", "Ответ драйвера"],
    ["响应已提交", "Response Submitted", "Ответ отправлен"],
    ["未提交响应", "No Response Submitted", "Ответ не отправлен"],
    ["S 数据库已接收", "Received by S DB", "Принято БД S"],
    ["仿真模型已接受指令", "Accepted by Simulator", "Принято симулятором"],
    ["失败或未确认", "Failed / Unconfirmed", "Сбой / Не подтв."],
    ["仍待核对", "Pending Review", "Ждёт проверки"],
    ["未确认", "Unconfirmed", "Не подтв."],
    ["未结案", "Open", "Не закрыто"],
    ["未结束", "Active", "Активно"],
    ["状态待确认", "Awaiting Confirm", "Ждёт подтверждения"],
    ["未关联回采验证", "No Feedback Rule", "Без проверки ОС"],
    ["快照已过期", "Snapshot Stale", "Снимок устарел"],
    ["数据无效", "Invalid Quality", "Недостоверные данные"],
    ["数据超时", "Data Stale", "Устаревшие данные"],
    ["源质量不合格", "Bad Source Quality", "Плохое качество ист."],
    ["源时标超前", "Source Time Ahead", "Метка времени впереди"],
    ["无源时标", "No Source Time", "Нет метки времени"],
    ["无时标", "No Timestamp", "Без метки времени"],
    ["测点缺失", "Point Missing", "Точка отсутствует"],
    ["定义已修改，等待采集", "Config changed, waiting poll", "Изменено, ждёт опроса"],
    ["独立后台采集中", "Background Collecting", "Фоновый сбор"],
    ["尚未执行采集", "Not collected yet", "Сбор ещё не выполнялся"],
    ["尚未采集", "Not collected", "Не опрошено"],
    ["采集完成", "Collection Complete", "Сбор завершён"],
    ["采集已完成", "Collection Complete", "Сбор завершён"],
    ["配置已保存", "Configuration saved", "Настройки сохранены"],
    ["测点已保存", "Point saved", "Точка сохранена"],
    ["测点已新增", "Point added", "Точка добавлена"],
    ["点值已更新", "Value updated", "Значение обновлено"],
    ["通道已保存", "Channel saved", "Канал сохранён"],
    ["通道已新增", "Channel added", "Канал добавлен"],
    ["记录已创建", "Record created", "Запись создана"],
    ["记录已更新", "Record updated", "Запись обновлена"],
    ["记录已删除", "Record deleted", "Запись удалена"],
    ["规约参数已保存", "Protocol params saved", "Параметры сохранены"],
    ["规约参数已删除", "Protocol params deleted", "Параметры удалены"],
    ["规约服务已启动", "Protocol service started", "Служба запущена"],
    ["规约服务已停止", "Protocol service stopped", "Служба остановлена"],
    ["服务已启动", "Service started", "Служба запущена"],
    ["服务已停止", "Service stopped", "Служба остановлена"],
    ["服务不可用", "Service unavailable", "Служба недоступна"],
    ["服务异常", "Service fault", "Сбой службы"],
    ["启动请求已发送", "Start requested", "Запрос запуска отправлен"],
    ["停止请求已发送", "Stop requested", "Запрос остановки отправлен"],
    ["指令已提交", "Command submitted", "Команда отправлена"],
    ["指令已发送", "Command sent", "Команда передана"],
    ["指令已提交，等待通信线程下发", "Command queued for comm thread", "Команда в очереди потока"],
    ["操作已受理", "Request accepted", "Запрос принят"],
    ["操作已完成", "Completed", "Выполнено"],
    ["TCP 指令服务配置已保存", "TCP command server config saved", "Настройки TCP-сервера сохранены"],
    ["已执行全量更新", "Full refresh executed", "Полное обновление выполнено"],
    ["已结案，旧命令未重发。", "Resolved without resending.", "Закрыто без повторной отправки."],
    ["CAN 帧已发送", "CAN frame sent", "Кадр CAN отправлен"],
    ["进程已退出，未收到正常退出状态", "Process exited unexpectedly", "Процесс завершился аварийно"],
    ["写库已停用，自动通信暂停", "DB writer stopped; auto-comm paused", "Запись БД остановлена; автосвязь на паузе"],
    ["未连接，请先 connect()", "Not connected; call connect() first", "Нет соединения; выполните connect()"],
    ["参数已配置", "Configured", "Настроено"],
    ["该规约尚未配置参数", "No protocol params configured", "Параметры не заданы"],
    ["通道异常", "Channel Fault", "Сбой канала"],
    ["监听", "Listen", "Сервер"],
    ["远端", "Remote", "Клиент"],
    ["正在读取…", "Loading…", "Загрузка…"],
    ["正在加载通道…", "Loading channels…", "Загрузка каналов…"],
    ["正在加载名称…", "Loading names…", "Загрузка имён…"],
    ["正在加载源点…", "Loading source points…", "Загрузка исходных точек…"],
    ["正在读取日志文件列表…", "Loading log files…", "Загрузка списка файлов…"],
    ["正在读取文件目录…", "Loading directory…", "Загрузка каталога…"],
    ["正在读取采样点…", "Loading trend points…", "Загрузка точек тренда…"],
    ["正在读取测点…", "Loading points…", "Загрузка точек…"],
    ["正在读取点映射…", "Loading mappings…", "Загрузка привязок…"],
    ["正在检索…", "Searching…", "Поиск…"],
    ["正在检索日志…", "Searching logs…", "Поиск в журналах…"],
    ["正在按条件检索…", "Filtering…", "Фильтрация…"],
    ["正在校验数据库…", "Validating database…", "Проверка БД…"],
    ["正在检查…", "Checking…", "Проверка…"],
    ["正在保存…", "Saving…", "Сохранение…"],
    ["正在刷新…", "Refreshing…", "Обновление…"],
    ["暂无数据", "No data", "Нет данных"],
    ["暂无记录", "No records", "Нет записей"],
    ["暂无定义", "No definitions", "Нет определений"],
    ["暂无测点", "No points", "Нет точек"],
    ["暂无点映射", "No point mappings", "Нет привязок"],
    ["暂无日志", "No logs", "Нет журналов"],
    ["暂无连接", "No connections", "Нет подключений"],
    ["暂无诊断", "No diagnostics", "Нет диагностики"],
    ["暂无 SOE 事件", "No SOE events", "Нет событий SOE"],
    ["暂无 SOE 转发样本", "No SOE samples", "Нет данных SOE"],
    ["暂无写库等待样本", "No DB wait samples", "Нет данных ожидания БД"],
    ["暂无指令入库样本", "No command write samples", "Нет данных записи команд"],
    ["暂无 Modbus 请求样本", "No Modbus request samples", "Нет данных Modbus"],
    ["暂无匹配文件", "No matching files", "Нет подходящих файлов"],
    ["暂无匹配日志", "No matching logs", "Нет подходящих записей"],
    ["暂无匹配的日志文件", "No matching log files", "Нет подходящих файлов"],
    ["当前目录没有匹配文件", "No matching files in directory", "В каталоге нет файлов"],
    ["此目录没有数据库或子目录", "No databases or folders here", "Нет баз данных или папок"],
    ["没有匹配的记录", "No matching records", "Нет совпадений"],
    ["没有匹配的测点", "No matching points", "Нет подходящих точек"],
    ["没有匹配的量测", "No matching measurements", "Нет подходящих измерений"],
    ["没有匹配的日志", "No matching logs", "Нет подходящих записей"],
    ["没有符合筛选条件的记录", "No records match the filter", "Нет записей по фильтру"],
    ["（没有匹配内容）", "(No matching entries)", "(Совпадений нет)"],
    ["暂无通道，请先在“通道定义”中创建通道。", "No channels yet. Create one in Channels first.", "Каналов нет. Сначала создайте канал."],
    ["暂无采样点。可在测点表格中右键加入实时曲线。", "No trend points yet. Check or right-click points to add.", "Нет точек тренда. Выберите точки в таблице."],
    ["勾选表格中的测点开始采样", "Select points in the table to start plotting", "Выберите точки в таблице для графика"],
    ["右键表格中的测点行设为采样点", "Right-click a table row to add as sampling point", "Нажмите ПКМ на строку таблицы для добавления точки"],
    ["时间", "Time", "Время"],
    ["当前时段暂无样本", "No samples in this time range", "Нет данных за выбранный период"],
    ["当前曲线均已隐藏", "All series are currently hidden", "Все кривые скрыты"],
    ["请在测点页面加入实时曲线", "Add points from a points table first", "Добавьте точки со страницы точек"],
    ["绑定量测后可绘制曲线", "Bind a measurement to plot", "Привяжите измерение для графика"],
    ["请求失败", "Request failed", "Ошибка запроса"],
    ["读取失败", "Read failed", "Ошибка чтения"],
    ["刷新失败", "Refresh failed", "Ошибка обновления"],
    ["筛选失败", "Filter failed", "Ошибка фильтрации"],
    ["下发失败", "Send failed", "Ошибка отправки"],
    ["读取日志失败", "Failed to load logs", "Ошибка чтения журнала"],
    ["数据库操作失败", "Database operation failed", "Ошибка операции с БД"],
    ["没有需要保存的修改", "No unsaved changes", "Нет несохранённых изменений"],
    ["请先选择通道", "Please select a channel first", "Сначала выберите канал"],
    ["请先新增设备", "Please add a device first", "Сначала добавьте устройство"],
    ["请先选择日志文件或输入完整日期时间", "Select a log file or enter a full date/time range", "Выберите файл или укажите интервал времени"],
    ["配置请到“数据与定义 → 通道数据”修改", "Edit configs under Data & Schema → Channels", "Настройки изменяются в разделе «Данные и схемы → Каналы»"],
    ["主站与服务端独立测试入口", "Standalone Master & Server Test Entry", "Тестирование мастера и сервера"],
    ["连接、测点和通道实时状态", "Live Connections, Points & Channels", "Статус связей, точек и каналов"],
    ["退出自动通信", "Disable Auto-Comm", "Выкл. автосвязь"],
    ["（左键显隐，右键设置）", "(Click to toggle, right-click for menu)", "(ЛКМ — скрыть, ПКМ — меню)"],

    // ==================== 表单 placeholder / title / aria-label ====================
    ["搜索 RTU、名称或规约", "Search RTU, name or protocol", "Поиск RTU, имени или протокола"],
    ["输入 RTU 编号", "Enter RTU ID", "Введите № RTU"],
    ["筛选进程、RTU 或 PID", "Filter process, RTU or PID", "Фильтр: процесс, RTU или PID"],
    ["协议、HEX 或日志内容", "Protocol, HEX or log text", "Протокол, HEX или текст лога"],
    ["按属性名称过滤", "Filter by attribute name", "Фильтр по атрибуту"],
    ["按名称过滤测点", "Filter points by name", "Фильтр точек по имени"],
    ["按名称或点号过滤", "Filter by name or point no", "Фильтр по имени или №"],
    ["按测点名称查找", "Search by point name", "Поиск по имени точки"],
    ["按源测点名称查找", "Search by source point name", "Поиск по исх. точке"],
    ["搜索名称、编码或主键…", "Search name, code or key…", "Поиск имени, кода или ключа…"],
    ["查找字段名称…", "Find field name…", "Поиск имени поля…"],
    ["输入文件名关键字", "Filename keyword", "Имя файла"],
    ["搜索记录", "Search records", "Поиск записей"],
    ["搜索通信线程", "Search comm threads", "Поиск потоков связи"],
    ["搜索编辑字段", "Search fields", "Поиск полей"],
    ["输入下发值", "Enter command value", "Введите значение команды"],
    ["输入新值", "Enter new value", "Введите новое значение"],
    ["自动选择", "Auto", "Авто"],
    ["RTU 名称或点名", "RTU or point name", "Имя RTU или точки"],
    ["预期值 = 命令值 × 比例 + 偏移", "Expected = Command × Scale + Offset", "Ожид. = Команда × Коэфф. + Смещ."],
    ["相对于工作区根目录，使用 / 分隔", "Relative to workspace root, use /", "Относительно корня, разделитель /"],
    ["按进程或当前 RTU 通道过滤日志文件", "Filter logs by process or RTU channel", "Фильтр логов по процессу или каналу"],
    ["按报文保存时的通道号筛选", "Filter by packet channel ID", "Фильтр по каналу кадров"],
    ["按转发通道筛选", "Filter by forwarding channel", "Фильтр по каналу ретрансляции"],
    ["筛选 RTU 编号", "Filter by RTU ID", "Фильтр по № RTU"],
    ["筛选协议参数通道", "Filter protocol channel", "Фильтр канала протокола"],
    ["筛选进程", "Filter process", "Фильтр процесса"],
    ["查看运行日志", "View runtime logs", "Открыть журнал работы"],
    ["查看通道日志", "View channel logs", "Открыть журнал канала"],
    ["显示日志筛选条件", "Show log filters", "Показать фильтры логов"],
    ["隐藏日志筛选条件，扩大内容显示区域", "Hide log filters to expand view", "Скрыть фильтры для расширения области"],
    ["上一页文件", "Previous file page", "Предыдущая страница файлов"],
    ["下一页文件", "Next file page", "Следующая страница файлов"],
    ["关闭详情", "Close details", "Закрыть детали"],
    ["关闭表结构", "Close schema", "Закрыть схему"],
    ["关闭编辑窗口", "Close editor", "Закрыть редактор"],
    ["关闭映射编辑", "Close mapping editor", "Закрыть редактор привязок"],
    ["关闭下发窗口", "Close command dialog", "Закрыть окно команды"],
    ["关闭运行参数配置", "Close runtime settings", "Закрыть параметры"],
    ["关闭 TCP 指令服务配置", "Close TCP server config", "Закрыть настройки TCP"],
    ["数据库记录概览", "Database overview", "Обзор записей БД"],
    ["通信线程状态", "Comm thread status", "Статус потоков связи"],
    ["采集概况", "Collector overview", "Обзор сбора"],
    ["每页记录数", "Rows per page", "Строк на странице"],
    ["读取日志行数", "Batch line limit", "Лимит строк"],
    ["显示字段", "Visible columns", "Отображаемые поля"],
    ["记录类别", "Log category", "Категория журнала"],
    ["日志类型", "Log level", "Уровень лога"],
    ["日志方向", "Packet direction", "Направление"],
    ["日志检索范围", "Search scope", "Область поиска"],
    ["日志关键词", "Log keyword", "Ключевое слово"],
    ["四遥类型", "Point kind", "Тип точки"],
    ["量测类型", "Measurement type", "Тип измерения"],
    ["RX=服务接收，TX=服务发送", "RX = Received, TX = Transmitted", "RX = Приём, TX = Передача"],

    // ==================== 协议/枚举下拉常用项 ====================
    ["0 · 否", "0 · No", "0 · Нет"],
    ["1 · 是", "1 · Yes", "1 · Да"],
    ["0 · 自动默认", "0 · Auto Default", "0 · Авто"],
    ["0 · 大端", "0 · Big Endian", "0 · Big Endian"],
    ["1 · 小端", "1 · Little Endian", "1 · Little Endian"],
    ["0 · 请求后断开", "0 · Close After Request", "0 · Закрывать после запроса"],
    ["1 · 保持连接", "1 · Keep Alive", "1 · Удерживать"],
    ["1 · 选择执行", "1 · Select & Execute", "1 · Выбор и выполнение"],
    ["2 · 直接执行", "2 · Direct Execute", "2 · Прямое выполнение"],
    ["N · 无校验", "N · None", "N · Без чётности"],
    ["E · 偶校验", "E · Even", "E · Чётный"],
    ["O · 奇校验", "O · Odd", "O · Нечётный"],
    ["yc · 遥测", "yc · Analog", "yc · ТИ"],
    ["yx · 遥信", "yx · Binary", "yx · ТС"],
    ["yk · 遥控", "yk · Control", "yk · ТУ"],
    ["yt · 遥调", "yt · Setpoint", "yt · ТР"],
    ["big · 大端", "big · Big Endian", "big · Big Endian"],
    ["little · 小端", "little · Little Endian", "little · Little Endian"],
    ["bool · 布尔", "bool · Boolean", "bool · Логический"],
    ["int · 有符号整数", "int · Signed Int", "int · Целое со знаком"],
    ["uint · 无符号整数", "uint · Unsigned Int", "uint · Беззнаковое целое"],
    ["float · 浮点数", "float · Float", "float · Вещественное"],
    ["str · 字符串", "str · String", "str · Строка"],
    ["1 · 线圈", "1 · Coils", "1 · Катушки"],
    ["2 · 离散输入", "2 · Discrete Inputs", "2 · Дискретные входы"],
    ["3 · 保持寄存器", "3 · Holding Registers", "3 · Регистры хранения"],
    ["4 · 输入寄存器", "4 · Input Registers", "4 · Входные регистры"],
    ["5 · 单线圈", "5 · Single Coil", "5 · Одна катушка"],
    ["6 · 单寄存器", "6 · Single Register", "6 · Один регистр"],
    ["16 · 多寄存器", "16 · Multiple Registers", "16 · Несколько регистров"],

    // ==================== 设备指令与运行日志 ====================
    ["设备控制", "Device Control", "Управление"],
    ["指令下发", "Command Dispatch", "Выдача команд"],
    ["指令定义", "Command Mappings", "Настройка ТУ/ТР"],
    ["指令点", "Commands", "Точки ТУ/ТР"],
    ["指令流水", "Command Log", "Журнал ТУ/ТР"],
    ["指令属性", "Command Attr", "Атрибут ТУ/ТР"],
    ["指令类型", "Command Type", "Тип команды"],
    ["指令映射", "Command Mapping", "Привязка ТУ/ТР"],
    ["新增指令映射", "Add Command", "Добавить ТУ/ТР"],
    ["编辑指令映射", "Edit Command", "Изменить ТУ/ТР"],
    ["目标设备指令", "Target Device Command", "Целевое управление"],
    ["目标 scdfe_c 指令点", "Target scdfe_c Point", "Целевая точка scdfe_c"],
    ["设定下限", "Min Setpoint", "Мин. уставка"],
    ["设定上限", "Max Setpoint", "Макс. уставка"],
    ["禁用控制（闭锁）", "Disable Control (Interlock)", "Блокировка управления"],
    ["控制状态", "Control State", "Состояние"],
    ["当前设定值", "Setpoint", "Уставка"],
    ["限值", "Limits", "Пределы"],
    ["指令/回执时间", "Cmd / Ack Time", "Время ком./квит."],
    ["合/启 (1)", "Close / Start (1)", "Вкл (1)"],
    ["分/停 (0)", "Open / Stop (0)", "Откл (0)"],
    ["下发", "Send", "Отправить"],
    ["全部状态", "All States", "Все состояния"],
    ["空闲", "Idle", "Ожидание"],
    ["待回执", "Pending Ack", "Ожид. квитанции"],
    ["执行成功", "Succeeded", "Выполнено"],
    ["执行失败", "Failed", "Ошибка"],
    ["控制禁用", "Disabled", "Заблокировано"],
    ["指令下发与回执流水", "Command Dispatch & Ack Stream", "Поток команд и квитанций"],
    ["全部进程", "All Processes", "Все процессы"],
    ["全部级别", "All Levels", "Все уровни"],
    ["全部小时文件", "All Hourly Files", "Все файлы"],
    ["搜索日志关键词", "Search log keyword", "Поиск по логам"],
    ["加载更早日志", "Load Earlier Logs", "Загрузить ранее"],
    ["日志内容", "Log Message", "Сообщение"],
    ["确认下发遥控指令", "Confirm YK Dispatch", "Подтвердить команду ТУ"],
    ["确认下发遥调指令", "Confirm YT Dispatch", "Подтвердить уставку ТР"],
    ["确认删除指令映射", "Confirm Delete Command", "Удалить привязку ТУ/ТР"],
    ["确认下发", "Dispatch", "Отправить"],
    ["告警中心", "Alarms", "Аварии"],
    ["全部确认", "Ack All", "Квитировать все"],
    ["未确认", "Unacked", "Неквитировано"],
    ["已确认", "Acked", "Квитировано"],
    ["活动告警", "Active Alarms", "Активные аварии"],
    ["指令失败", "Command Failed", "Ошибка ТУ/ТР"],
    ["就地指令（YK / YT）", "Local Command (YK / YT)", "Местное управление (ТУ/ТР)"],
    ["实时监控", "Live Monitor", "Мониторинг"],
    ["就地指令", "Commands", "Команды"],
    ["仅异常", "Alarms Only", "Только аварии"],
    ["仅运行", "Running Only", "Только в работе"],
    ["+ 对比", "+ Compare", "+ Сравнить"],
    ["同图对比", "Compare", "Сравнение"],
    ["返回单设备", "Single Device", "Один объект"],
    ["导出 CSV", "Export CSV", "Экспорт CSV"],
    ["控制日志", "Control Logs", "Логи управления"],
    ["工程配置 ↗", "Engineering ↗", "Инженерия ↗"],
    ["监控门户 ↗", "Portal ↗", "Портал ↗"],
    ["量测与参数", "Measurements & Params", "Измерения и параметры"],
    ["运行日志与记录", "Logs & Records", "Логи и журналы"],
    ["实时监视", "Live Monitor", "Мониторинг"],
    ["批量调参", "Batch Params", "Параметры"],
    ["文件日志", "File Logs", "Файлы логов"],
    ["同步绑定", "Auto Sync", "Автопривязка"],
    ["确认一键同步绑定", "Confirm Auto Sync", "Подтвердить автопривязку"],
    ["确认执行同步", "Run Sync", "Выполнить"],
    ["最近指令流水", "Recent Commands", "Последние команды"],
    ["历史告警", "Alarm History", "История аварий"],
    ["按 RTU 折叠", "Group by RTU", "Групп. по RTU"],
    ["确认本组", "Ack Group", "Квитир. группу"],
    ["转发在线", "Relay Online", "Ретрансл. вкл"],
    ["转发离线", "Relay Offline", "Ретрансл. откл"],
    ["已恢复", "Recovered", "Восстановлено"],
    ["活动中", "Active", "Активно"],
    // ==================== 极地管控智慧大屏 ====================
    ["极地管控", "Polar Cockpit", "Полярный щит"],
    ["极地运行总览", "Polar Operations", "Сводка станции"],
    ["累计供电", "Total Supply", "Выработка"],
    ["科考负荷", "Station Load", "Нагрузка"],
    ["累计节油", "Diesel Saved", "Экон. топлива"],
    ["累计减碳", "CO₂ Reduced", "Сниж. CO₂"],
    ["节油保供与自持", "Fuel Saving & Autonomy", "Автономность"],
    ["电氢孤网自持", "Island Autonomy", "Запас хода"],
    ["风机节油", "Wind Fuel Saved", "Ветер (топливо)"],
    ["光伏节油", "PV Fuel Saved", "ФЭП (топливо)"],
    ["储氢余量", "H₂ Reserve", "Запас H₂"],
    ["电源结构占比", "Generation Mix", "Структура ген."],
    ["绿电", "Green", "ВИЭ"],
    ["极地孤网智慧能量枢纽", "Polar Island Energy Hub", "Энергоузел станции"],
    ["光伏发电", "PV Generation", "Солнечная ФЭС"],
    ["风力发电", "Wind Generation", "Ветрогенерация"],
    ["电化学储能", "Battery Storage", "Аккумуляторы"],
    ["氢能制储", "H₂ Electrolysis/Storage", "Водород"],
    ["柴发保供", "Diesel Backup", "ДГУ резерв"],
    ["电储与氢电", "BESS & Fuel Cell", "АКБ и ТЭ"],
    ["源荷功率曲线", "Source & Load Curves", "График мощности"],
    ["极地能效与环境", "Polar Metrics & Weather", "Метрики и климат"],
    ["绿电占比", "Green Share", "Доля ВИЭ"],
    ["极地气温", "Ambient Temp", "Температура"],
    ["瞬时风速", "Wind Speed", "Скорость ветра"],
    ["光照辐照", "Irradiance", "Инсоляция"],
    ["双母线电压", "DC / AC Bus Voltage", "Напряж. шин"],
    ["告警 / RTU", "Alarms / RTU", "Аварии / RTU"],
    ["风光发电实绩", "Wind & PV Yield", "Выработка ВЭС/ФЭС"],
    ["风电累计发电", "Cumulative Wind", "ВЭС всего"],
    ["光伏累计发电", "Cumulative PV", "ФЭС всего"],
    ["储氢充放调度曲线", "BESS & H₂ Dispatch", "График АКБ/H₂"],
    ["暂无采样曲线", "No curve samples", "Нет данных графика"],
    ["耦合参数", "Coupling", "Связь"],
    ["本体参数", "General", "Основные"],
    ["电气参数", "Electrical", "Электрические"],
    ["设备参数", "Parameters", "Параметры"],
    ["交流侧", "AC Side", "Сторона AC"],
    ["直流侧", "DC Side", "Сторона DC"],
    ["氢能侧", "H₂ Side", "Сторона H₂"],
    ["I 侧", "Side I", "Сторона I"],
    ["J 侧", "Side J", "Сторона J"],
    ["柴发参数", "Diesel", "ДГУ"],
    ["风机参数", "Wind Turbine", "ВЭУ"],
    ["光伏参数", "PV Array", "ФЭП"],
    ["储能参数", "Battery", "АКБ"],

    // ==================== 门户与工程台补齐静态词条 ====================
    ["南极秦岭站综合能量管理系统 · SCADA", "Antarctic Qinling Station EMS · SCADA", "СЭУ станции Циньлин · SCADA"],
    ["主导航", "Main Navigation", "Навигация"],
    ["全景流向", "Energy Flow", "Потоки энергии"],
    ["交直流微电网与氢能全景流向", "AC/DC Microgrid & Hydrogen Energy Flow", "Потоки энергии микросети AC/DC и H₂"],
    ["交直流微电网与氢能实时流向图", "Live AC/DC & H₂ Flow Diagram", "Схема потоков AC/DC и H₂"],
    ["微电网实时运行核心指标", "Live Microgrid Key Metrics", "Ключевые метрики микросети"],
    ["系统核心指标", "System KPIs", "Ключевые показатели"],
    ["新能源统计", "Renewable Summary", "Сводка ВИЭ"],
    ["新能源出力", "Renewable Power", "Мощность ВИЭ"],
    ["储能总功率", "Storage Power", "Мощность АКБ"],
    ["柴发总功率", "Diesel Power", "Мощность ДГУ"],
    ["总负荷", "Total Load", "Общая нагрузка"],
    ["刷新间隔", "Refresh Interval", "Период обновления"],
    ["自动刷新周期", "Auto Refresh Interval", "Период автообновления"],
    ["暂停", "Paused", "Пауза"],
    ["连接中", "Connecting", "Подключение"],
    ["连接异常", "Connection Error", "Ошибка связи"],
    ["请求超时", "Request Timeout", "Таймаут запроса"],
    ["保存失败", "Save Failed", "Ошибка сохранения"],
    ["加载中…", "Loading…", "Загрузка…"],
    ["加载曲线…", "Loading curves…", "Загрузка кривых…"],
    ["正在加载秦岭站 SVG 接线图…", "Loading Qinling Station SVG diagram…", "Загрузка схемы SVG станции Циньлин…"],
    ["无法加载潮流图 SVG", "Failed to load powerflow SVG", "Не удалось загрузить SVG схемы"],
    ["SVG 格式无效", "Invalid SVG format", "Некорректный формат SVG"],
    ["响应不是有效的 JSON", "Invalid JSON response", "Некорректный ответ JSON"],
    ["万kWh", "10k kWh", "10 тыс. кВт·ч"],
    ["吨", "t", "т"],
    ["吨 CO₂", "t CO₂", "т CO₂"],
    ["天", "d", "дн."],
    ["发", "Gen", "Ген."],
    ["/ 荷", "/ Load", "/ Нагр."],
    ["实时", "Live", "Текущ."],
    ["今日", "Today", "Сегодня"],
    ["风速", "Wind", "Ветер"],
    ["辐照度", "Irradiance", "Инсоляция"],
    ["储氢", "H₂ Storage", "Запас H₂"],
    ["风电", "Wind", "Ветер"],
    ["光伏", "PV", "ФЭС"],
    ["柴发", "Diesel", "ДГУ"],
    ["储能", "BESS", "АКБ"],
    ["制氢", "Electrolyzer", "Электролиз"],
    ["氢电", "Fuel Cell", "Топл. элемент"],
    ["氢能(氢电+/制氢-)", "H₂ (FC+ / EL-)", "H₂ (ТЭ+ / Эл-)"],
    ["交流风电", "AC Wind", "ВЭС AC"],
    ["直流风电", "DC Wind", "ВЭС DC"],
    ["交流光伏", "AC PV", "ФЭС AC"],
    ["直流光伏", "DC PV", "ФЭС DC"],
    ["交流储能", "AC Storage", "АКБ AC"],
    ["直流储能", "DC Storage", "АКБ DC"],
    ["交流负荷", "AC Load", "Нагрузка AC"],
    ["直流负荷", "DC Load", "Нагрузка DC"],
    ["交流母线", "AC Bus", "Шина AC"],
    ["直流母线", "DC Bus", "Шина DC"],
    ["DC/AC 变流", "DC/AC Converter", "Преобр. DC/AC"],
    ["电制氢", "Electrolyzer", "Электролизёр"],
    ["储氢罐", "H₂ Tank", "Бак H₂"],
    ["燃料电池", "Fuel Cell", "Топл. элемент"],
    ["充电", "Charging", "Заряд"],
    ["放电", "Discharging", "Разряд"],
    ["待机", "Standby", "Ожидание"],
    ["静置", "Idle", "Покой"],
    ["运行", "Running", "Работа"],
    ["停运", "Stopped", "Останов"],
    ["投运", "In Service", "В работе"],
    ["合闸", "Closed", "Вкл."],
    ["分闸", "Open", "Откл."],
    ["合闸 / 有效", "Closed / Valid", "Вкл. / Норма"],
    ["分闸 / 异常", "Open / Fault", "Откл. / Авария"],
    ["合/启", "Close/Start", "Вкл/Пуск"],
    ["分/停", "Open/Stop", "Откл/Стоп"],
    ["合 / 启 (1)", "Close / Start (1)", "Вкл / Пуск (1)"],
    ["分 / 停 (0)", "Open / Stop (0)", "Откл / Стоп (0)"],
    ["适应", "Fit", "Вписать"],
    ["适应窗口", "Fit to View", "Вписать в окно"],
    ["日曲线 →", "Trend →", "График →"],
    ["当分", "Min", "Мин"],
    ["当时", "Hour", "Час"],
    ["当日", "Day", "День"],
    ["当前", "Now", "Сейчас"],
    ["曲线时间窗", "Curve Window", "Окно графика"],
    ["曲线时间窗口", "Curve Time Window", "Окно времени"],
    ["时间步进", "Time Step", "Шаг времени"],
    ["向左走一个单位", "Previous Window", "Назад"],
    ["向右走一个单位", "Next Window", "Вперёд"],
    ["回到当前时段", "Jump to Now", "К текущему"],
    ["设备详情", "Device Details", "Оборудование"],
    ["设备详情视图", "Device Details View", "Детали оборудования"],
    ["设备参数与指令分页", "Device Parameters & Commands Tabs", "Вкладки параметров и команд"],
    ["量测详情", "Measurement Details", "Детали измерения"],
    ["量测上下限", "Measurement Limits", "Пределы измерения"],
    ["下限（min）", "Lower Limit (min)", "Нижний предел (min)"],
    ["上限（max）", "Upper Limit (max)", "Верхний предел (max)"],
    ["下限 (min)", "Min", "Мин"],
    ["上限 (max)", "Max", "Макс"],
    ["留空不设限", "Empty = unlimited", "Пусто — без предела"],
    ["点击修改上下限", "Click to edit limits", "Изменить пределы"],
    ["设限", "Limits", "Пределы"],
    ["搜索定位设备", "Search device", "Поиск объекта"],
    ["搜索定位设备…", "Locate device…", "Найти объект…"],
    ["筛选设备名称", "Filter device", "Фильтр объектов"],
    ["筛选设备名称…", "Filter device name…", "Фильтр по имени…"],
    ["搜索设备或属性…", "Search device or attr…", "Поиск объекта/поля…"],
    ["搜索测点", "Search points", "Поиск точек"],
    ["搜索测点名称或点号…", "Search point name or no…", "Поиск имени/№ точки…"],
    ["搜索告警", "Search alarms", "Поиск аварий"],
    ["关键字检索…", "Search keyword…", "Поиск по слову…"],
    ["设备列表", "Device List", "Список объектов"],
    ["设备类别", "Device Category", "Категория"],
    ["设备状态筛选", "Device State Filter", "Фильтр состояния"],
    ["请选择左侧设备", "Select a device on the left", "Выберите объект слева"],
    ["将当前设备主指标加入多设备同图对比", "Add primary metric to multi-device comparison", "Добавить в сравнение"],
    ["告警类型", "Alarm Type", "Тип аварии"],
    ["告警范围", "Alarm Scope", "Область аварий"],
    ["确认状态", "Ack State", "Квитирование"],
    ["质量状态", "Quality", "Качество"],
    ["量测状态", "Status", "Статус"],
    ["越上限", "Over High Limit", "Превышение макс."],
    ["越下限", "Under Low Limit", "Ниже мин."],
    ["越上 / 越下限", "Over / Under Limit", "Выход за пределы"],
    ["通信异常", "Comm Fault", "Сбой связи"],
    ["正常量测", "Valid Meas", "Дост. изм."],
    ["无配置", "Unconfigured", "Не настроено"],
    ["未采集", "Not Sampled", "Нет опроса"],
    ["查看越限告警", "View limit alarms", "Аварии пределов"],
    ["查看通信异常告警", "View comm alarms", "Аварии связи"],
    ["详情 / 限值", "Detail / Limits", "Детали / Пределы"],
    ["首次触发", "First Seen", "Первое появл."],
    ["更新时间", "Updated", "Обновлено"],
    ["确认时间", "Acked At", "Квитировано"],
    ["恢复时间", "Recovered At", "Восстановлено"],
    ["RTU 与通信通道", "RTUs & Channels", "RTU и каналы"],
    ["四遥点表", "Point Table", "Таблица точек"],
    ["通信视图", "Comm View", "Вид связи"],
    ["按 RTU 筛选", "Filter by RTU", "Фильтр по RTU"],
    ["按进程筛选", "Filter by process", "Фильтр по процессу"],
    ["日志级别", "Log Level", "Уровень лога"],
    ["报文方向", "Direction", "Направление"],
    ["日志关键字", "Log Keyword", "Ключевое слово"],
    ["日志文件", "Log Files", "Файлы логов"],
    ["全部最新日志", "All Latest Logs", "Все последние логи"],
    ["目标端点", "Endpoint", "Адрес"],
    ["绑定 RTU", "Bound RTUs", "Привязанные RTU"],
    ["最近心跳", "Last Heartbeat", "Последний пульс"],
    ["接收帧", "RX Frames", "Принято кадров"],
    ["错误数", "Errors", "Ошибки"],
    ["诊断信息", "Diagnostics", "Диагностика"],
    ["原始值", "Raw Value", "Сырое"],
    ["工程值", "Eng Value", "Инж. знач."],
    ["属性", "Attribute", "Атрибут"],
    ["设定值", "Setpoint", "Уставка"],
    ["输入设定值", "Enter setpoint", "Введите уставку"],
    ["索引", "Index", "Индекс"],
    ["表名", "Table", "Таблица"],
    ["关键参数", "Key Params", "Ключевые пар."],
    ["环境与数据源", "Environment & Sources", "Среда и источники"],
    ["模型源", "Model DB", "БД модели"],
    ["实时源", "Device DB", "БД устройств"],
    ["采集源", "FES DB", "БД сбора"],
    ["展开", "Expand", "Развернуть"],
    ["收起", "Collapse", "Свернуть"],
    ["定位", "Locate", "Найти"],
    ["确认", "Ack", "Квит."],
    ["全部已确认", "All Acked", "Все квитированы"],
    ["确认全部告警", "Acknowledge All Alarms", "Квитировать все аварии"],
    ["确认将当前全部未确认活动告警标记为已确认？", "Acknowledge all active unacknowledged alarms?", "Квитировать все активные неквитированные аварии?"],
    ["当前筛选条件下无活动告警", "No active alarms match filter", "Нет активных аварий"],
    ["暂无历史告警记录", "No alarm history", "История аварий пуста"],
    ["暂无模型参数", "No model parameters", "Нет параметров модели"],
    ["模型库无此设备参数", "No parameters in model DB", "Нет параметров в БД модели"],
    ["暂无设备模型参数", "No device model parameters", "Нет параметров оборудования"],
    ["暂无可绘制的日曲线采样数据", "No trend samples available", "Нет данных для графика"],
    ["该时段暂无采样数据", "No samples in this period", "Нет данных за период"],
    ["暂无采样", "No samples", "Нет данных"],
    ["当前无可导出的告警记录", "No alarms to export", "Нет аварий для экспорта"],
    ["当前无可导出的曲线数据", "No trend data to export", "Нет данных для экспорта"],
    ["最多同时对比 8 条曲线", "Up to 8 series can be compared", "Максимум 8 кривых для сравнения"],
    ["无匹配设备", "No matching devices", "Объекты не найдены"],
    ["无匹配四遥测点", "No matching points", "Точки не найдены"],
    ["暂无 RTU 记录", "No RTU records", "Нет записей RTU"],
    ["暂无通信通道", "No comm channels", "Нет каналов связи"],
    ["当前筛选条件下暂无日志", "No logs match current filter", "Нет записей лога"],
    ["请输入有效的遥调设定值", "Enter a valid numeric setpoint", "Введите корректную уставку"],
    ["遥调设定值必须为有限数值", "Setpoint must be a finite number", "Уставка должна быть конечным числом"],
    ["量测上下限必须为有限数值或留空", "Limits must be finite numbers or empty", "Пределы должны быть числами или пустыми"],
    ["量测上限必须大于下限，无法修改", "Upper limit must be greater than lower limit", "Верхний предел должен превышать нижний"],

    // ==================== scdfe_d 工程台补齐词条 ====================
    ["5s 刷新", "5s Refresh", "Авто 5с"],
    ["Web 服务 (web)", "Web Service (web)", "Веб-служба (web)"],
    ["量测采集 (collector)", "Collector (collector)", "Сбор данных (collector)"],
    ["指令监视 (control)", "Command Relay (control)", "Ретрансл. команд (control)"],
    ["导入模型", "Import Model", "Импорт модели"],
    ["导出", "Export", "Экспорт"],
    ["使用", "Use", "Выбрать"],
    ["来源", "Source", "Источник"],
    ["级别", "Level", "Уровень"],
    ["设备 / 属性", "Device / Attr", "Объект / Поле"],
    ["执行状态", "Exec Status", "Статус вып."],
    ["新增映射", "Add Mapping", "Добавить привязку"],
    ["过滤属性", "Filter attr", "Фильтр поля"],
    ["搜索设备或指令属性", "Search device or command attr", "Поиск объекта/команды"],
    ["按指令点名称查找", "Search command point name", "Поиск точки ТУ/ТР"],
    ["关闭指令编辑", "Close command editor", "Закрыть редактор"],
    ["进入指令下发 →", "Command Dispatch →", "Выдача команд →"],
    ["选中的量测", "Selected Measurement", "Выбранное измерение"],
    ["量测上限", "High Limit", "Верхн. предел"],
    ["量测下限", "Low Limit", "Нижн. предел"],
    ["量测有效 / 绑定", "Valid / Bound", "Дост. / Привяз."],
    ["量测视图模式", "Measurement View Mode", "Режим просмотра"],
    ["日志与记录切换", "Logs & Records Switch", "Переключение логов"],
    ["导出当前量测映射为 CSV", "Export measurement mappings CSV", "Экспорт привязок в CSV"],
    ["导出指令映射为 CSV", "Export command mappings CSV", "Экспорт команд в CSV"],
    ["按表名.设备名.属性从 scdfe_c 自动匹配绑定 YK/YT", "Auto-bind YK/YT from scdfe_c by Table.Device.Attr", "Автопривязка ТУ/ТР из scdfe_c"],
    ["按表名.设备名.属性从源库自动匹配绑定", "Auto-bind measurements from source DB by Table.Device.Attr", "Автопривязка измерений из источника"],

    // ==================== 量测 / 指令 / 模型参数三语词典 ====================
    ["设备类型", "Device Type", "Тип объекта"],
    ["关联节点", "Connected Node", "Узел подключения"],
    ["交流节点", "AC Node", "Узел AC"],
    ["直流节点", "DC Node", "Узел DC"],
    ["首端节点", "From Node", "Нач. узел"],
    ["末端节点", "To Node", "Кон. узел"],
    ["控制模式", "Control Mode", "Режим упр."],
    ["交流侧控制", "AC Control", "Упр. AC"],
    ["直流侧控制", "DC Control", "Упр. DC"],
    ["I 侧控制", "Side-I Control", "Упр. стор. I"],
    ["J 侧控制", "Side-J Control", "Упр. стор. J"],
    ["投运状态", "Service State", "Состояние"],
    ["初始状态", "Initial State", "Нач. состояние"],
    ["开关位置", "Breaker Position", "Полож. выкл."],
    ["运行状态", "Run Status", "Статус работы"],
    ["故障信号", "Fault Signal", "Сигнал аварии"],
    ["过载告警", "Overload Alarm", "Перегрузка"],
    ["有功功率", "Active Power", "Акт. мощность"],
    ["无功功率", "Reactive Power", "Реакт. мощность"],
    ["视在功率", "Apparent Power", "Полн. мощность"],
    ["功率因数", "Power Factor", "Коэф. мощн."],
    ["频率", "Frequency", "Частота"],
    ["电流", "Current", "Ток"],
    ["温度", "Temperature", "Температура"],
    ["A 相电流", "Phase A Current", "Ток фазы A"],
    ["B 相电流", "Phase B Current", "Ток фазы B"],
    ["C 相电流", "Phase C Current", "Ток фазы C"],
    ["AB 线电压", "Line Voltage AB", "Лин. напр. AB"],
    ["BC 线电压", "Line Voltage BC", "Лин. напр. BC"],
    ["CA 线电压", "Line Voltage CA", "Лин. напр. CA"],
    ["交流有功", "AC Active Power", "Акт. мощн. AC"],
    ["交流无功", "AC Reactive Power", "Реакт. мощн. AC"],
    ["交流电压", "AC Voltage", "Напр. AC"],
    ["交流电流", "AC Current", "Ток AC"],
    ["直流功率", "DC Power", "Мощн. DC"],
    ["直流电压", "DC Voltage", "Напр. DC"],
    ["直流电流", "DC Current", "Ток DC"],
    ["首端有功", "From Active P", "Нач. акт. P"],
    ["首端无功", "From Reactive Q", "Нач. реакт. Q"],
    ["首端电压", "From Voltage", "Нач. напр."],
    ["首端线电压", "From Line V", "Нач. лин. U"],
    ["首端电流", "From Current", "Нач. ток"],
    ["首端视在", "From Apparent S", "Нач. полн. S"],
    ["末端有功", "To Active P", "Кон. акт. P"],
    ["末端无功", "To Reactive Q", "Кон. реакт. Q"],
    ["末端电压", "To Voltage", "Кон. напр."],
    ["末端电流", "To Current", "Кон. ток"],
    ["荷电状态 SOC", "State of Charge (SOC)", "Заряд SOC"],
    ["健康度 SOH", "State of Health (SOH)", "Состояние SOH"],
    ["氢气压力", "H₂ Pressure", "Давление H₂"],
    ["氢气流量", "H₂ Flow", "Расход H₂"],
    ["太阳辐照度", "Solar Irradiance", "Инсоляция"],
    ["有功设定", "Active P Set", "Уставка P"],
    ["无功设定", "Reactive Q Set", "Уставка Q"],
    ["电压设定", "Voltage Set", "Уставка U"],
    ["电流设定", "Current Set", "Уставка I"],
    ["压力设定", "Pressure Set", "Уставка давл."],
    ["流量设定", "Flow Set", "Уставка расх."],
    ["交流有功设定", "AC P Set", "Уставка P AC"],
    ["交流无功设定", "AC Q Set", "Уставка Q AC"],
    ["交流电压设定", "AC V Set", "Уставка U AC"],
    ["直流功率设定", "DC P Set", "Уставка P DC"],
    ["直流电压设定", "DC V Set", "Уставка U DC"],
    ["额定容量", "Rated Capacity", "Ном. мощность"],
    ["额定电压", "Rated Voltage", "Ном. напр."],
    ["额定电量", "Rated Energy", "Ном. ёмкость"],
    ["额定压力", "Rated Pressure", "Ном. давление"],
    ["额定转速", "Rated Speed", "Ном. обороты"],
    ["额定风速", "Rated Wind Speed", "Ном. ветер"],
    ["基准电压", "Base Voltage", "Баз. напр."],
    ["基准有功", "Base Active P", "Баз. P"],
    ["基准无功", "Base Reactive Q", "Баз. Q"],
    ["有功上限", "Active P Max", "Макс. P"],
    ["有功下限", "Active P Min", "Мин. P"],
    ["无功上限", "Reactive Q Max", "Макс. Q"],
    ["无功下限", "Reactive Q Min", "Мин. Q"],
    ["电压上限", "Voltage Max", "Макс. U"],
    ["电压下限", "Voltage Min", "Мин. U"],
    ["电流上限", "Current Max", "Макс. I"],
    ["流量上限", "Flow Max", "Макс. расх."],
    ["流量下限", "Flow Min", "Мин. расх."],
    ["交流有功上限", "AC P Max", "Макс. P AC"],
    ["交流有功下限", "AC P Min", "Мин. P AC"],
    ["交流电流上限", "AC I Max", "Макс. I AC"],
    ["交流电压上限", "AC V Max", "Макс. U AC"],
    ["交流电压下限", "AC V Min", "Мин. U AC"],
    ["直流功率上限", "DC P Max", "Макс. P DC"],
    ["直流功率下限", "DC P Min", "Мин. P DC"],
    ["直流电流上限", "DC I Max", "Макс. I DC"],
    ["直流电压上限", "DC V Max", "Макс. U DC"],
    ["直流电压下限", "DC V Min", "Мин. U DC"],
    ["I 侧功率上限", "Side-I P Max", "Макс. P (I)"],
    ["I 侧功率下限", "Side-I P Min", "Мин. P (I)"],
    ["I 侧电流上限", "Side-I I Max", "Макс. I (I)"],
    ["I 侧电压上限", "Side-I V Max", "Макс. U (I)"],
    ["I 侧电压下限", "Side-I V Min", "Мин. U (I)"],
    ["J 侧功率上限", "Side-J P Max", "Макс. P (J)"],
    ["J 侧功率下限", "Side-J P Min", "Мин. P (J)"],
    ["J 侧电流上限", "Side-J I Max", "Макс. I (J)"],
    ["J 侧电压上限", "Side-J V Max", "Макс. U (J)"],
    ["J 侧电压下限", "Side-J V Min", "Мин. U (J)"],
    ["电阻 R", "Resistance R", "Сопротивл. R"],
    ["电抗 X", "Reactance X", "Реактанс X"],
    ["电纳 B", "Susceptance B", "Проводим. B"],
    ["损耗系数 R1", "Loss Coeff R1", "Коэф. пот. R1"],
    ["损耗系数 R2", "Loss Coeff R2", "Коэф. пот. R2"],
    ["电制氢系数", "P2H Coeff", "Коэф. эл-H₂"],
    ["氢发电系数", "H2P Coeff", "Коэф. H₂-эл"],
    ["压比", "Compression Ratio", "Степень сжатия"],
    ["流导系数", "Flow Conductance", "Пропуск. спос."],
    ["柴发型号", "Diesel Model", "Модель ДГУ"],
    ["燃油牌号", "Fuel Grade", "Марка топлива"],
    ["燃油消耗率", "Fuel Rate", "Расход топлива"],
    ["油箱容量", "Tank Capacity", "Объём бака"],
    ["风机型号", "Turbine Model", "Модель ВЭУ"],
    ["切入风速", "Cut-in Wind", "Скорость пуска"],
    ["切出风速", "Cut-out Wind", "Скорость ост."],
    ["叶轮直径", "Rotor Diameter", "Диаметр ротора"],
    ["轮毂高度", "Hub Height", "Высота оси"],
    ["光伏组件型号", "PV Module Model", "Модель ФЭП"],
    ["组件效率", "Module Efficiency", "КПД модуля"],
    ["阵列面积", "Array Area", "Площадь массива"],
    ["MPPT 路数", "MPPT Channels", "Каналы MPPT"],
    ["参考辐照度", "Ref. Irradiance", "Ном. инсоляция"],
    ["参考温度", "Ref. Temperature", "Ном. темп."],
    ["温度系数", "Temp. Coeff", "Темп. коэф."],
    ["储能类型", "Storage Type", "Тип АКБ"],
    ["电池簇数", "Battery Racks", "Кол-во стоек"],
    ["充放电效率", "Round-trip Eff.", "КПД цикла"],
    ["最大充电功率", "Max Charge P", "Макс. заряд"],
    ["最大放电功率", "Max Discharge P", "Макс. разряд"],
    ["初始 SOC", "Initial SOC", "Нач. SOC"],
    ["SOC 上限", "SOC Max", "Макс. SOC"],
    ["SOC 下限", "SOC Min", "Мин. SOC"],
    ["启停控制", "Start / Stop", "Пуск / Стоп"],

    // ==================== 运行态势战情大屏三语词典 ====================
    ["运行态势", "Ops Posture", "Опер. обстановка"],
    ["电网运行态势摘要", "Grid Ops Summary", "Сводка режима сети"],
    ["系统频率", "Grid Freq", "Частота"],
    ["交流母线", "AC Bus", "Шина AC"],
    ["直流母线", "DC Bus", "Шина DC"],
    ["总发电", "Total Gen", "Генерация"],
    ["功率平衡", "Power Balance", "Баланс мощн."],
    ["未确认告警", "Unacked Alarms", "Неквит. аварии"],
    ["电气安全裕度", "Electrical Safety Margin", "Запас безопасности"],
    ["运行稳定", "Stable", "Стабильно"],
    ["需关注", "Attention", "Внимание"],
    ["越限预警", "Limit Alert", "Выход за предел"],
    ["交流母线 (380V)", "AC Bus (380V)", "Шина AC (380В)"],
    ["直流母线 (750V)", "DC Bus (750V)", "Шина DC (750В)"],
    ["电储能 SOC", "BESS SOC", "АКБ SOC"],
    ["实时源荷功率构成", "Live Gen vs Load Mix", "Состав генерации/нагрузки"],
    ["电储放电", "BESS Disch.", "Разряд АКБ"],
    ["电储充电", "BESS Chg.", "Заряд АКБ"],
    ["全站主设备态势矩阵", "Primary Equipment Matrix", "Матрица оборудования"],
    ["发电", "Gen", "Генер."],
    ["储氢", "ESS/H₂", "АКБ/H₂"],
    ["变流", "Conv", "Преобр."],
    ["开关", "Sw", "Выкл."],
    ["仅异常", "Faults", "Сбои"],
    ["当前无异常设备", "No abnormal equipment", "Нет аварийного оборудования"],
    ["全站源荷与绿电态势曲线", "Gen, Load & Green Share Trend", "Тренд генерации, нагрузки и ВИЭ"],
    ["绿电 %", "Green %", "ВИЭ %"],
    ["态势时间窗", "Posture Time Window", "Окно тренда"],
    ["实时高优告警快报", "Live Priority Alarms", "Приоритетные аварии"],
    ["告警中心 →", "Alarms →", "Аварии →"],
    ["通信链路健康雷达", "Comm Link Health Radar", "Радар линий связи"],
    ["通信图 →", "Comm →", "Связь →"],
    ["当前无未确认告警", "No unacknowledged alarms", "Нет неквитированных аварий"],
    ["系统运行正常", "System normal", "Система в норме"],
    ["悬浮", "Float", "Плав."],
    ["内嵌", "Dock", "Закр."],
    ["隐藏左栏", "Hide Sidebar", "Скрыть панель"],
    ["台", "units", "шт."],

    // ==================== 南极气象与环境工况耦合三语词典 ====================
    ["气温", "Temp", "Темп."],
    ["工况输入", "Weather Input", "Метео-ввод"],
    ["南极气象与环境工况", "Antarctic Weather & Operating Condition", "Метеоусловия Антарктики"],
    ["南极气象工况输入", "Antarctic Weather Input", "Ввод метеоусловий"],
    ["气象数据来源", "Weather Source", "Источник метео"],
    ["现场实测", "Live Sensors", "Датчики"],
    ["工况推演", "Scenario Sim", "Симуляция"],
    ["自定义工况", "Custom Case", "Свой режим"],
    ["极昼晴朗", "Polar Day Clear", "Поляр. день"],
    ["强下降风", "Katabatic Gale", "Сток. ураган"],
    ["极夜极寒", "Polar Night Freeze", "Поляр. ночь"],
    ["暴雪重冰", "Blizzard & Ice", "Метель и лёд"],
    ["静风阴天", "Calm Overcast", "Штиль/пасм."],
    ["环境气温", "Ambient Temp", "Темп. воздуха"],
    ["太阳辐照", "Solar Irradiance", "Инсоляция"],
    ["大气气压", "Baro Pressure", "Атм. давление"],
    ["叶片覆冰", "Blade Icing", "Обледенение"],
    ["无覆冰", "None", "Нет"],
    ["轻度覆冰", "Light Icing", "Лёгкое"],
    ["中度覆冰", "Moderate Icing", "Среднее"],
    ["重度覆冰", "Severe Icing", "Сильное"],
    ["积雪天气", "Snow / Sky", "Снег / погода"],
    ["晴朗", "Clear", "Ясно"],
    ["阴云", "Overcast", "Пасмурно"],
    ["吹雪", "Blowing Snow", "Позёмка"],
    ["暴雪积雪", "Blizzard / Snow", "Метель / снег"],
    ["风寒体感", "Wind Chill", "Ощущ. темп."],
    ["空气密度", "Air Density", "Плотн. возд."],
    ["风电耦合", "Wind Coupling", "ВЭУ коэф."],
    ["光伏温效", "PV Thermal Eff", "КПД ФЭП"],
    ["电储温容", "BESS Cold Cap", "Ёмкость АКБ"],
    ["采暖增荷", "Heating Delta", "Доп. обогрев"],
    ["风耦", "Wind", "ВЭУ"],
    ["光效", "PV", "ФЭП"],
    ["储容", "BESS", "АКБ"],
    ["采暖", "Heat", "Обогр."],
    ["切出", "Cut-out", "Откл."],
    ["恢复实测", "Reset to Live", "Сброс на датчики"],
    ["应用生效", "Apply", "Применить"],
    ["绿电优先消纳", "Prioritize green power absorption", "Приоритет ВИЭ"],
    ["风机超速切出 · 柴储顶峰保供", "Wind cut-out · Diesel & BESS peak support", "Откл. ВЭУ · резерв ДГУ и АКБ"],
    ["极寒重冰保供 · 启动采暖与柴发备载", "Extreme cold & icing · Heating & diesel backup", "Мороз и лёд · обогрев и ДГУ"],
    ["大风寒潮关注 · 预留储能热备", "Gale/cold watch · Keep BESS spinning reserve", "Шторм/мороз · резерв АКБ"],
    ["无风无光低出力 · 氢电柴发协同", "Calm dark lull · H₂ & diesel coordination", "Штиль и тьма · H₂ и ДГУ"],
    ["极昼风光充沛 · 制氢储能消纳", "Polar day surplus · Electrolyzer & BESS charge", "Избыток ВИЭ · заряд и H₂"],
    ["极夜无光", "Polar Night", "Поляр. ночь"],
    ["已恢复现场实测气象", "Restored to live sensor weather", "Возврат к датчикам"],
    ["南极气象工况已应用生效", "Antarctic weather scenario applied", "Метеоусловия применены"],
    ["极地气象", "Polar Weather", "Поляр. метео"],
    ["覆冰 / 天气", "Icing / Sky", "Лёд / Погода"],
    ["风耦 / 储容", "Wind / BESS", "ВЭУ / АКБ"],
    ["全屏显示", "Fullscreen", "Полный экран"],
    ["退出全屏", "Exit Fullscreen", "Выход из полного экрана"],
    // ==================== 全站日/月/年统计报表与曲线 ====================
    ["统计报表", "Statistics", "Статистика"],
    ["统计周期", "Period", "Период"],
    ["按日", "Daily", "День"],
    ["按月", "Monthly", "Месяц"],
    ["按年", "Yearly", "Год"],
    ["上一周期", "Previous", "Назад"],
    ["下一周期", "Next", "Вперёд"],
    ["今日", "Today", "Сегодня"],
    ["本月", "This Month", "Этот месяц"],
    ["今年", "This Year", "Этот год"],
    ["已记录日期", "Recorded Dates", "Даты с данными"],
    ["已记录日期快选", "Quick Pick Recorded Date", "Быстрый выбор даты"],
    ["选择日期", "Select Date", "Выбор даты"],
    ["选择年份", "Select Year", "Выбор года"],
    ["选择月份", "Select Month", "Выбор месяца"],
    ["选择统计年份", "Select Year", "Выбор года"],
    ["曲线模式", "Chart Mode", "Режим графика"],
    ["电量柱线", "Energy Mix", "Баланс энергии"],
    ["多源曲线", "Multi-Source", "По источникам"],
    ["峰荷绿电", "Peak & Green", "Пики и ВИЭ"],
    ["历史库真实数据覆盖范围", "Recorded History Coverage", "Диапазон данных в БД"],
    ["总发电", "Total Gen", "Генерация"],
    ["总用电", "Total Load", "Потребление"],
    ["储能放/充", "BESS Dis/Chg", "АКБ Разр/Зар"],
    ["氢发/制氢", "FC / Elec", "ТЭ / Электр."],
    ["峰值负荷", "Peak Load", "Пик нагрузки"],
    ["峰值发电", "Peak Gen", "Пик генерации"],
    ["储能SOC", "BESS SOC", "SOC АКБ"],
    ["有效时段", "Valid Slots", "Периодов"],
    ["点击下钻", "Click to drill down", "Клик — детализация"],
    ["该时段暂无历史记录", "No recorded history for this period", "Нет данных за период"],
    ["时段", "Period", "Период"],
    ["风电(kWh)", "Wind (kWh)", "ВЭУ (кВт·ч)"],
    ["光伏(kWh)", "PV (kWh)", "ФЭП (кВт·ч)"],
    ["柴发(kWh)", "Diesel (kWh)", "ДГУ (кВт·ч)"],
    ["储能放(kWh)", "BESS Dis (kWh)", "Разр. АКБ (кВт·ч)"],
    ["储能充(kWh)", "BESS Chg (kWh)", "Зар. АКБ (кВт·ч)"],
    ["氢发(kWh)", "FC (kWh)", "ТЭ (кВт·ч)"],
    ["制氢(kWh)", "Elec (kWh)", "H₂ (кВт·ч)"],
    ["总发电(kWh)", "Total Gen (kWh)", "Всего ген. (кВт·ч)"],
    ["总用电(kWh)", "Total Load (kWh)", "Всего потр. (кВт·ч)"],
    ["绿电(%)", "Green (%)", "ВИЭ (%)"],
    ["峰荷(kW)", "Peak (kW)", "Пик (кВт)"],
    ["储能SOC(%)", "BESS SOC (%)", "SOC АКБ (%)"],
    ["采样(分)", "Samples (m)", "Выборки (мин)"],
    ["合计 / 极值", "Total / Peak", "Итого / Пик"],
    ["储能放电", "BESS Discharge", "Разряд АКБ"],
    ["储能充电", "BESS Charge", "Заряд АКБ"],
    ["氢燃料发电", "Fuel Cell Gen", "Топлив. элемент"],
    ["制氢耗电", "Electrolyzer", "Электролиз"],
    ["总用电负荷", "Total Load", "Общая нагрузка"],
    ["无采样", "No Data", "Нет данных"],
    ["分", "m", "мин"],
    ["月", "M", "мес"],
    ["年", "Y", "г."],
    // ==================== 3D 站区 / 能流桑基 / 专项分析 / 数据完整率 ====================
    ["3D 站区", "3D Station", "3D Станция"],
    ["专项分析", "Analytics", "Аналитика"],
    ["能流桑基", "Energy Sankey", "Санки энергии"],
    ["数据完整率", "Data Completeness", "Полнота данных"],
    ["电源侧 → 负荷 / 制氢 / 储能充电", "Sources → Load / H₂ / BESS Charge", "Источники → Нагрузка / H₂ / Заряд АКБ"],
    ["常规负荷", "Base Load", "Базовая нагрузка"],
    ["3D 机位视角", "3D Camera Views", "Ракурсы 3D"],
    ["全景", "Overview", "Обзор"],
    ["主楼", "Main Bldg", "Главный корпус"],
    ["极昼极夜模式", "Polar Day / Night", "Полярный день / ночь"],
    ["极昼", "Polar Day", "Поляр. день"],
    ["极夜", "Polar Night", "Поляр. ночь"],
    ["环绕", "Orbit", "Вращение"],
    ["巡游", "Tour", "Тур"],
    ["浮标", "Labels", "Метки"],
    ["重置", "Reset", "Сброс"],
    ["秦岭主楼负荷", "Qinling Main Load", "Нагрузка главного корпуса"],
    ["风电阵列", "Wind Farm", "Ветропарк"],
    ["光伏方阵", "PV Array", "ФЭП массив"],
    ["电化学储能舱", "BESS Station", "АКБ контейнер"],
    ["氢能与储氢站", "Hydrogen Hub", "Водородный узел"],
    ["柴发保供舱", "Diesel Backup", "Дизельный резерв"],
    ["交直流母线中枢", "AC/DC Bus Router", "Шина AC/DC"],
    ["风电总出力", "Total Wind", "Всего ВЭУ"],
    ["光伏总出力", "Total PV", "Всего ФЭП"],
    ["柴发总出力", "Total Diesel", "Всего ДГУ"],
    ["储能总功率", "Total BESS", "Всего АКБ"],
    ["全站总发电", "Total Generation", "Общая генерация"],
    ["全站总负荷", "Total Load", "Общая нагрузка"],
    ["常规科考负荷", "Station Load", "Нагрузка станции"],
    ["实测风速", "Measured Wind", "Скорость ветра"],
    ["太阳辐照", "Irradiance", "Инсоляция"],
    ["平均 SOC", "Avg SOC", "Средний SOC"],
    ["储氢 SOC", "H₂ Tank SOC", "SOC бака H₂"],
    ["储氢压力", "H₂ Pressure", "Давление H₂"],
    ["制氢功率", "Electrolyzer Power", "Мощность электр."],
    ["制氢负荷", "Electrolyzer Load", "Нагрузка H₂"],
    ["绿电率", "Green Share", "Доля ВИЭ"],
    ["源荷特性", "Source-Load", "Характеристики"],
    ["储能与氢能", "BESS & H₂", "АКБ и H₂"],
    ["多测点小多图", "Small Multiples", "Мультиграфики"],
    ["风速 — 风电总出力特性", "Wind Speed vs Wind Power", "Ветер — мощность ВЭУ"],
    ["辐照 — 光伏总出力特性", "Irradiance vs PV Power", "Инсоляция — мощность ФЭП"],
    ["风光单机实时出力对比", "Wind & PV Unit Output Comparison", "Сравнение мощности агрегатов"],
    ["电化学储能单元均衡矩阵", "BESS Unit Balance Matrix", "Баланс модулей АКБ"],
    ["氢能系统实时工艺流向", "Hydrogen Process Flow", "Схема водородной системы"],
    ["储能 SOC 与储氢压力历史趋势", "BESS SOC & H₂ Pressure Trend", "Тренд SOC АКБ и давления H₂"],
    ["测点选择", "Point Selector", "Выбор точек"],
    ["筛选设备或测点…", "Filter devices or points…", "Фильтр устройств и точек…"],
    ["同步时间轴小多图", "Synced Small Multiples", "Синхронные мини-графики"],
    ["交流电制氢", "AC Electrolyzer", "Электролизёр AC"],
    ["集装格式储氢罐", "H₂ Storage Tank", "Резервуар H₂"],
    ["直流燃料电池", "DC Fuel Cell", "Топливный элемент DC"],
    ["产氢运行", "Producing H₂", "Выработка H₂"],
    ["发电运行", "Generating", "Генерация"],
    ["热备待机", "Standby", "Резерв"],
    ["待机", "Idle", "Ожидание"],
    ["风电出力", "Wind Power", "Мощность ВЭУ"],
    ["光伏出力", "PV Power", "Мощность ФЭП"],
    ["暂无实测历史散点", "No historical scatter points", "Нет исторических точек"],
    ["暂无储能与储氢历史趋势", "No BESS/H₂ trend data", "Нет данных тренда АКБ/H₂"],
    ["请从左侧勾选测点进行小多图对比", "Select points on the left to compare", "Выберите точки слева для сравнения"],
    ["最多同时对比 8 条测点曲线", "Up to 8 curves can be compared simultaneously", "Максимум 8 кривых одновременно"],
    ["近 14 天核心设备采样完整率", "Core Device Sampling Completeness", "Полнота сбора данных по устройствам"],
    ["近 7 天", "Last 7 Days", "За 7 дн."],
    ["近 14 天", "Last 14 Days", "За 14 дн."],
    ["近 30 天", "Last 30 Days", "За 30 дн."],
    ["平均完整率", "Avg Completeness", "Средняя полнота"],
    ["设备 / 子系统", "Device / Subsystem", "Устройство / подсистема"],
    ["均值", "Avg", "Сред."],
    ["无采集记录", "No records", "Нет записей"],
    ["暂无核心设备采样完整率记录", "No completeness records available", "Нет данных о полноте сбора"],
    ["单元", "units", "мод."],
    ["风", "W", "ВЭУ"],
    ["光", "PV", "ФЭП"],
    // ==================== 软件说明书与下载 ====================
    ["软件说明书", "Software Manual", "Руководство ПО"],
    ["同期对比", "YoY Compare", "Сравнение г/г"],
    ["同比", "YoY", "Г/г"],
    ["去年同期", "Last Year", "Прошлый год"],
    ["去年同期无记录", "No Prior-Year Data", "Нет данных прошл. года"],
    ["对比期", "Baseline", "Базовый период"],
    ["月报归档", "Monthly Archives", "Архив отчётов"],
    ["月度运行报表归档", "Monthly Operation Report Archives", "Архив месячных отчётов"],
    ["立即归档", "Archive Now", "Архивировать"],
    ["已归档", "Archived", "В архиве"],
    ["归档完成", "Archived", "Готово"],
    ["正在归档…", "Archiving…", "Архивация…"],
    ["归档失败", "Archive Failed", "Ошибка архивации"],
    ["暂无已归档月报，可选择月份立即归档", "No monthly archives yet", "Нет архивных отчётов"],
    ["预览", "Preview", "Просмотр"],
    ["有效天数", "Valid Days", "Дней с данными"],
    ["劣化预警", "Degradation Alert", "Деградация"],
    ["劣化", "Degraded", "Снижение"],
    ["关注", "Watch", "Внимание"],
    ["样本不足", "Insufficient Samples", "Мало данных"],
    ["全量自动实测", "Full Auto Measured", "Полный автозамер"],
    ["去年同期总发电", "Prior-Year Gen", "Ген. прошл. года"],
    ["理论基准", "Theory Ref", "Теор. кривая"],
    ["实测均值", "Actual Avg", "Факт. среднее"],
    ["理论参考", "Expected Ref", "Расч. опорное"],
    ["风场健康", "Wind Fleet Healthy", "ВЭС в норме"],
    ["点击定位到设备图", "Click to locate in Devices", "Открыть в оборудовании"],
    ["点击查看该 RTU 四遥测点", "Click to inspect RTU points", "Открыть точки RTU"],
    ["手工", "Manual", "Ручной"],
    ["实测", "Measured", "Факт"],
    ["无光照", "No Irradiance", "Нет солнца"],
    ["辐照", "Irradiance", "Инсоляция"],
    ["手动", "Manual", "Ручн."],
    ["读取中…", "Loading…", "Загрузка…"],
    ["加载失败", "Load Failed", "Ошибка загрузки"],
    ["暂无链路", "No Links", "Нет каналов"],
    ["暂无日志文件", "No Log Files", "Нет файлов логов"],
    ["无匹配日志文件", "No Matching Logs", "Нет совпадений"],
    ["当前", "Now", "Сейчас"],
    ["完整率", "Completeness", "Полнота"],
    ["发电", "Gen", "Ген."],
    ["用电", "Load", "Нагр."],
    ["绿电", "Green", "ВИЭ"],
    ["软件说明书 ↗", "Manual ↗", "Руководство ↗"],
    ["在线阅读", "Read Online", "Читать онлайн"],
    ["下载 HTML", "Download HTML", "Скачать HTML"],
    ["下载 PDF", "Download PDF", "Скачать PDF"],
    ["在线查阅软件说明书", "Open Software Manual", "Открыть руководство ПО"],
    ["下载软件说明书 (HTML)", "Download Manual (HTML)", "Скачать руководство (HTML)"],
    ["下载软件说明书 (PDF)", "Download Manual (PDF)", "Скачать руководство (PDF)"],
    // ==================== AI 运维助手 (DeepSeek + Harness) ====================
    ["AI 助手", "AI Copilot", "ИИ-помощник"],
    ["AI 运维助手", "AI Ops Copilot", "ИИ-помощник SCADA"],
    ["AI 运维助手 (DeepSeek)", "AI Ops Copilot (DeepSeek)", "ИИ-помощник (DeepSeek)"],
    ["秦岭站 SCADA 智能运维副驾", "Qinling SCADA AI Ops Copilot", "ИИ-помощник SCADA Циньлин"],
    ["离线巡检", "Offline Patrol", "Автоном. обход"],
    ["全站巡检", "Station Patrol", "Обход станции"],
    ["告警排障", "Alarm Triage", "Разбор аварий"],
    ["风机劣化", "Wind Health", "Диагн. ВЭУ"],
    ["通信丢包", "Comm Loss", "Потери связи"],
    ["今日发电", "Today Energy", "Выработка дня"],
    ["当前页诊断", "Inspect View", "Анализ экрана"],
    ["新运维会话", "New Session", "Новая сессия"],
    ["新建会话", "New Session", "Новая сессия"],
    ["删除当前会话", "Delete Session", "Удалить сессию"],
    ["导出纪要", "Export Notes", "Экспорт отчёта"],
    ["模型设置", "Model Settings", "Настройки модели"],
    ["快速预设", "Preset", "Пресет"],
    ["自定义", "Custom", "Свой"],
    ["最大工具步数", "Max Tool Steps", "Макс. шагов"],
    ["允许审批后执行高危控调", "Allow high-risk control after approval", "Разрешить упр. после одобрения"],
    ["测试连接", "Test", "Проверить"],
    ["保存配置", "Save", "Сохранить"],
    ["发送", "Send", "Отправить"],
    ["停止", "Stop", "Стоп"],
    ["深度思考过程", "Reasoning Trace", "Ход рассуждений"],
    ["Harness 工具轨迹", "Harness Tool Trace", "Трасса инструментов"],
    ["高危控调审批", "High-Risk Control Approval", "Одобрение команды"],
    ["运维操作确认", "Ops Action Confirmation", "Подтверждение действия"],
    ["参数与预检详情", "Parameters & Dry-Run Preview", "Параметры и проверка"],
    ["拒绝", "Reject", "Отклонить"],
    ["批准执行", "Approve & Run", "Одобрить"],
    ["批准执行（高危）", "Approve High-Risk", "Одобрить (риск)"],
    ["已批准执行", "Approved & Executed", "Выполнено"],
    ["已拒绝", "Rejected", "Отклонено"],
    ["已过期", "Expired", "Истекло"],
    ["待审批", "Pending", "Ожидает"],
    ["配置已保存", "Settings saved", "Сохранено"],
    ["连通成功", "Connected", "Подключено"],
    ["连通失败", "Connection failed", "Ошибка связи"],
    ["输入运维问题或指令（Enter 发送，Shift+Enter 换行）…", "Ask about station status or run a check (Enter to send)…", "Введите запрос по станции (Enter — отправить)…"],
    ["输入运维问题或指令（Enter 发送/入队，Shift+Enter 换行，↑↓ 翻历史）…", "Enter command (Enter to send/queue, Shift+Enter newline, ↑↓ history)…", "Введите команду (Enter — отправ./в очередь, ↑↓ история)…"],
    ["历史指令", "Command History", "История команд"],
    ["筛选历史指令…", "Filter commands…", "Фильтр команд…"],
    ["全部时间", "All Time", "За всё время"],
    ["今天", "Today", "Сегодня"],
    ["近 24 小时", "Last 24h", "За 24 часа"],
    ["近 7 天", "Last 7 Days", "За 7 дней"],
    ["近 30 天", "Last 30 Days", "За 30 дней"],
    ["全部状态", "All Status", "Все статусы"],
    ["已完成", "Completed", "Завершено"],
    ["处理中", "Running", "Выполняется"],
    ["失败", "Failed", "Ошибка"],
    ["已中止", "Cancelled", "Прервано"],
    ["日志", "Log", "Журнал"],
    ["结果", "Result", "Результат"],
    ["分屏", "Split", "Разделить"],
    ["等候序列", "Queued Commands", "Очередь команд"],
    ["清空队列", "Clear Queue", "Очистить очередь"],
    ["清空历史指令", "Clear History", "Очистить историю"],
    ["插入当前", "Steer Now", "Вставить сейчас"],
    ["入队", "Queue", "В очередь"],
    ["中止", "Cancel", "Прервать"],
    ["查看结果", "View Result", "Открыть результат"],
    ["填入编辑重发", "Edit & Resend", "Редактировать"],
    ["删除该条历史", "Delete Entry", "Удалить запись"],
    ["清空全部历史", "Clear All History", "Очистить всю историю"],
    ["确认删除", "Delete", "Удалить"],
    ["复制", "Copy", "Копировать"],
    ["已复制", "Copied", "Скопировано"],
    ["重试", "Retry", "Повторить"],
    ["撤回编辑", "Edit", "Править"],
  ];

  for (const [zh, en, ru] of PHRASES) {
    I18N_DICT["zh-CN"][zh] = zh;
    I18N_DICT["en-US"][zh] = en;
    I18N_DICT["ru-RU"][zh] = ru;
  }

  // 参数化动态句式规则：按顺序匹配含数字、时间、ID 或动态片段的文案
  const PATTERN_RULES = [
    [
      /^(\d{4}-\d{2}-\d{2})\s+逐时统计$/,
      { "en-US": (_, d) => `${d} Hourly Statistics`, "ru-RU": (_, d) => `${d} · Почасовая статистика` },
    ],
    [
      /^(\d{4}-\d{2})\s+逐日统计$/,
      { "en-US": (_, m) => `${m} Daily Statistics`, "ru-RU": (_, m) => `${m} · Посуточная статистика` },
    ],
    [
      /^(\d{4})年\s+逐月统计$/,
      { "en-US": (_, y) => `${y} Monthly Statistics`, "ru-RU": (_, y) => `${y} · Помесячная статистика` },
    ],
    [
      /^更新于\s+(.+)$/,
      { "en-US": (_, v) => `Updated ${v}`, "ru-RU": (_, v) => `Обновлено ${v}` },
    ],
    [
      /^已刷新\s+(.+)$/,
      { "en-US": (_, v) => `Refreshed ${v}`, "ru-RU": (_, v) => `Обновлено ${v}` },
    ],
    [
      /^检查于\s+(.+)$/,
      { "en-US": (_, v) => `Checked ${v}`, "ru-RU": (_, v) => `Проверено ${v}` },
    ],
    [
      /^匹配\s*(\d+)\s*\/\s*全部\s*(\d+)$/,
      { "en-US": (_, a, b) => `Matched ${a} / ${b}`, "ru-RU": (_, a, b) => `Найдено ${a} / ${b}` },
    ],
    [
      /^匹配\s*(\d+)\s*个\s*RTU$/,
      { "en-US": (_, n) => `Matched ${n} RTU`, "ru-RU": (_, n) => `Найдено RTU: ${n}` },
    ],
    [
      /^运行\s*(\d+)\s*\/\s*总数\s*(\d+)$/,
      { "en-US": (_, a, b) => `Running ${a} / ${b}`, "ru-RU": (_, a, b) => `Работает ${a} / ${b}` },
    ],
    [
      /^共\s*(\d+)\s*项量测$/,
      { "en-US": (_, n) => `${n} measurements`, "ru-RU": (_, n) => `Всего измерений: ${n}` },
    ],
    [
      /^共\s*(\d+)\s*项可配置量测$/,
      { "en-US": (_, n) => `${n} configurable`, "ru-RU": (_, n) => `Настраиваемых: ${n}` },
    ],
    [
      /^共\s*(\d+)\s*个(?:通信)?通道$/,
      { "en-US": (_, n) => `${n} channels`, "ru-RU": (_, n) => `Всего каналов: ${n}` },
    ],
    [
      /^共\s*(\d+)\s*条\s*·\s*当前\s*(.+?)\s*条$/,
      { "en-US": (_, total, cur) => `${total} total · showing ${cur}`, "ru-RU": (_, total, cur) => `Всего ${total} · показано ${cur}` },
    ],
    [
      /^共\s*(\d+)\s*条$/,
      { "en-US": (_, n) => `${n} items`, "ru-RU": (_, n) => `Всего: ${n}` },
    ],
    [
      /^已选\s*(\d+)\s*条$/,
      { "en-US": (_, n) => `${n} selected`, "ru-RU": (_, n) => `Выбрано: ${n}` },
    ],
    [
      /^本批匹配\s*(\d+)\s*条$/,
      { "en-US": (_, n) => `${n} matches in batch`, "ru-RU": (_, n) => `Совпадений в порции: ${n}` },
    ],
    [
      /^第\s*(\d+)\s*批\s*·\s*(\d+)\s*个文件$/,
      { "en-US": (_, b, f) => `Batch ${b} · ${f} file(s)`, "ru-RU": (_, b, f) => `Порция ${b} · файлов: ${f}` },
    ],
    [
      /^第\s*(\d+)\s*\/\s*(\d+)\s*页[，,·\s]*共\s*(\d+)\s*[点条]$/,
      { "en-US": (_, p, t, n) => `Page ${p}/${t} · ${n} total`, "ru-RU": (_, p, t, n) => `Стр. ${p}/${t} · всего ${n}` },
    ],
    [
      /^第\s*(\d+)\s*\/\s*(\d+)\s*页$/,
      { "en-US": (_, p, t) => `Page ${p} / ${t}`, "ru-RU": (_, p, t) => `Стр. ${p} / ${t}` },
    ],
    [
      /^(\d+)\s*个文件$/,
      { "en-US": (_, n) => `${n} files`, "ru-RU": (_, n) => `Файлов: ${n}` },
    ],
    [
      /^(\d+)\s*条$/,
      { "en-US": (_, n) => `${n}`, "ru-RU": (_, n) => `${n}` },
    ],
    [
      /^(\d+)\s*点$/,
      { "en-US": (_, n) => `${n} pts`, "ru-RU": (_, n) => `${n} т.` },
    ],
    [
      /^(\d+)\s*项$/,
      { "en-US": (_, n) => `${n} items`, "ru-RU": (_, n) => `${n} поз.` },
    ],
    [
      /^(\d+)\s*秒$/,
      { "en-US": (_, n) => `${n}s`, "ru-RU": (_, n) => `${n}с` },
    ],
    [
      /^当前周期\s*(\d+)\s*秒$/,
      { "en-US": (_, n) => `Interval: ${n}s`, "ru-RU": (_, n) => `Период: ${n}с` },
    ],
    [
      /^(\d{4})\s*年$/,
      { "en-US": (_, y) => `${y}`, "ru-RU": (_, y) => `${y} г.` },
    ],
    [
      /^(\d{1,2})\s*月$/,
      { "en-US": (_, m) => `M${m}`, "ru-RU": (_, m) => `${m} мес.` },
    ],
    [
      /^(\d{1,2})\s*日$/,
      { "en-US": (_, d) => `D${d}`, "ru-RU": (_, d) => `${d} д.` },
    ],
    [
      /^(\d{1,2})\s*时$/,
      { "en-US": (_, h) => `${h}:00`, "ru-RU": (_, h) => `${h}:00` },
    ],
    [
      /^主进程\s*·\s*PID\s*(.+)$/,
      { "en-US": (_, pid) => `Main · PID ${pid}`, "ru-RU": (_, pid) => `Главный · PID ${pid}` },
    ],
    [
      /^退出码\s*(-?\d+)\s*·\s*期望运行$/,
      { "en-US": (_, c) => `Exit ${c} · Expected running`, "ru-RU": (_, c) => `Код ${c} · Ожидался запуск` },
    ],
    [
      /^退出码\s*(-?\d+)$/,
      { "en-US": (_, c) => `Exit ${c}`, "ru-RU": (_, c) => `Код ${c}` },
    ],
    [
      /^心跳\s+(.+)$/,
      { "en-US": (_, v) => `HB ${v}`, "ru-RU": (_, v) => `Пульс ${v}` },
    ],
    [
      /^采样\s+(.+)$/,
      { "en-US": (_, v) => `Sample ${v}`, "ru-RU": (_, v) => `Опрос ${v}` },
    ],
    [
      /^父\s+(.+)$/,
      { "en-US": (_, v) => `PPID ${v}`, "ru-RU": (_, v) => `Род. ${v}` },
    ],
    [
      /^启\s+(.+)$/,
      { "en-US": (_, v) => `Start ${v}`, "ru-RU": (_, v) => `Пуск ${v}` },
    ],
    [
      /^停\s+(.+)$/,
      { "en-US": (_, v) => `Stop ${v}`, "ru-RU": (_, v) => `Стоп ${v}` },
    ],
    [
      /^远端\s*·\s*(.+)$/,
      { "en-US": (_, v) => `Remote · ${v}`, "ru-RU": (_, v) => `Клиент · ${v}` },
    ],
    [
      /^监听\s*·\s*(.+)$/,
      { "en-US": (_, v) => `Listen · ${v}`, "ru-RU": (_, v) => `Сервер · ${v}` },
    ],
    [
      /^通道\s*(\S+)$/,
      { "en-US": (_, id) => `Channel ${id}`, "ru-RU": (_, id) => `Канал ${id}` },
    ],
    [
      /^RTU\s*(\d+)\s*·\s*自动通信$/,
      { "en-US": (_, id) => `RTU ${id} · Auto Comm`, "ru-RU": (_, id) => `RTU ${id} · Автосвязь` },
    ],
    [
      /^RTU\s*(\d+)\s*·\s*人工调试$/,
      { "en-US": (_, id) => `RTU ${id} · Manual Debug`, "ru-RU": (_, id) => `RTU ${id} · Отладка` },
    ],
    [
      /^运行日志目录：(.*)$/,
      { "en-US": (_, p) => `Runtime logs: ${p}`, "ru-RU": (_, p) => `Каталог логов: ${p}` },
    ],
    [
      /^报文目录：(.*)$/,
      { "en-US": (_, p) => `Packet logs: ${p}`, "ru-RU": (_, p) => `Каталог кадров: ${p}` },
    ],
    [
      /^最近采样\s*(.+?)\s*·\s*后台保留\s*(\d+)\s*分钟\s*·\s*虚线表示无效品质$/,
      {
        "en-US": (_, ts, m) => `Last ${ts} · Retention ${m}m · Dashed = invalid quality`,
        "ru-RU": (_, ts, m) => `Опрос ${ts} · Хранение ${m} мин · Пунктир = недост.`,
      },
    ],
    [
      /^最近采样\s*(.+?)\s*·\s*后台保留\s*(\d+)\s*分钟$/,
      {
        "en-US": (_, ts, m) => `Last ${ts} · Retention ${m}m`,
        "ru-RU": (_, ts, m) => `Опрос ${ts} · Хранение ${m} мин`,
      },
    ],
    [
      /^后台独立采样\s*·\s*最快\s*(\d+)\s*秒$/,
      { "en-US": (_, s) => `Per-point sampling · fastest ${s}s`, "ru-RU": (_, s) => `Раздельный опрос · мин. ${s} с` },
    ],
    [
      /^后台保留\s*(\d+)\s*分钟$/,
      { "en-US": (_, m) => `Retention ${m}m`, "ru-RU": (_, m) => `Хранение ${m} мин` },
    ],
    [
      /^切换至(左轴|右轴)$/,
      {
        "en-US": (_, ax) => `Move to ${ax === "左轴" ? "Left Axis" : "Right Axis"}`,
        "ru-RU": (_, ax) => `На ${ax === "左轴" ? "левую ось" : "правую ось"}`,
      },
    ],
    [
      /^移除曲线\s*·\s*(.+)$/,
      { "en-US": (_, name) => `Remove · ${name}`, "ru-RU": (_, name) => `Удалить · ${name}` },
    ],
    [
      /^加入实时曲线\s*·\s*(.+)$/,
      { "en-US": (_, name) => `Add to Trend · ${name}`, "ru-RU": (_, name) => `На график · ${name}` },
    ],
    [
      /^新增(.*)测点$/,
      { "en-US": (_, k) => `Add ${k ? k + " " : ""}Point`, "ru-RU": (_, k) => `Добавить точку${k ? " " + k : ""}` },
    ],
    [
      /^编辑(.*)测点$/,
      { "en-US": (_, k) => `Edit ${k ? k + " " : ""}Point`, "ru-RU": (_, k) => `Изменить точку${k ? " " + k : ""}` },
    ],
    [
      /^诊断(?:字段)?\s*(\d+)\s*项$/,
      { "en-US": (_, n) => `${n} diag fields`, "ru-RU": (_, n) => `Диагн. полей: ${n}` },
    ],
    // ==================== 门户动态数据模板（中/英/俄） ====================
    [
      /^实时在线\s*·\s*(.+)$/,
      { "en-US": (_, t) => `Online · ${t}`, "ru-RU": (_, t) => `Онлайн · ${t}` },
    ],
    [
      /^(--|\d+)\s*天$/,
      { "en-US": (_, d) => `${d} d`, "ru-RU": (_, d) => `${d} дн.` },
    ],
    [
      /^替代率\s*(.+)$/,
      { "en-US": (_, v) => `Replace ${v}`, "ru-RU": (_, v) => `Замещ. ${v}` },
    ],
    [
      /^风速\s*(.+)$/,
      { "en-US": (_, v) => `Wind ${v}`, "ru-RU": (_, v) => `Ветер ${v}` },
    ],
    [
      /^辐照\s*(.+)$/,
      { "en-US": (_, v) => `Irr ${v}`, "ru-RU": (_, v) => `Инсол. ${v}` },
    ],
    [
      /^储氢\s*(.+)$/,
      { "en-US": (_, v) => `H₂ ${v}`, "ru-RU": (_, v) => `H₂ ${v}` },
    ],
    [
      /^供氢\s*(.+)$/,
      { "en-US": (_, v) => `H₂ Out ${v}`, "ru-RU": (_, v) => `Подача H₂ ${v}` },
    ],
    [
      /^制氢\s*(.+)$/,
      { "en-US": (_, v) => `EL ${v}`, "ru-RU": (_, v) => `Эл. ${v}` },
    ],
    [
      /^氢电\s*(.+)$/,
      { "en-US": (_, v) => `FC ${v}`, "ru-RU": (_, v) => `ТЭ ${v}` },
    ],
    [
      /^(充电|放电|待机)\s+(.+)$/,
      {
        "en-US": (_, st, v) => `${st === "充电" ? "Chg" : st === "放电" ? "Dis" : "Idle"} ${v}`,
        "ru-RU": (_, st, v) => `${st === "充电" ? "Зар." : st === "放电" ? "Разр." : "Ожид."} ${v}`,
      },
    ],
    [
      /^占总负荷\s*(.+)$/,
      { "en-US": (_, v) => `${v} of load`, "ru-RU": (_, v) => `${v} нагрузки` },
    ],
    [
      /^发\s*(.+?)\s*\/\s*荷\s*(.+)$/,
      { "en-US": (_, g, l) => `Gen ${g} / Load ${l}`, "ru-RU": (_, g, l) => `Ген. ${g} / Нагр. ${l}` },
    ],
    [
      /^在线\s*(.+)$/,
      { "en-US": (_, v) => `Online ${v}`, "ru-RU": (_, v) => `В сети ${v}` },
    ],
    [
      /^发电\s*(.+?)\s*台$/,
      { "en-US": (_, v) => `Gen ${v}`, "ru-RU": (_, v) => `Ген. ${v}` },
    ],
    [
      /^运行\s*(.+?)\s*台$/,
      { "en-US": (_, v) => `Running ${v}`, "ru-RU": (_, v) => `В работе ${v}` },
    ],
    [
      /^·\s*(.+?)台(.*)$/,
      { "en-US": (_, n, rest) => `· ${n} units${rest}`, "ru-RU": (_, n, rest) => `· ${n} ед.${rest}` },
    ],
    [
      /^已刷新\s*(\d+)\s*项量测\s*·\s*断路器合闸\s*(.+)$/,
      {
        "en-US": (_, n, br) => `Updated ${n} meas · Breakers closed ${br}`,
        "ru-RU": (_, n, br) => `Обновлено ${n} изм. · Выкл. вкл. ${br}`,
      },
    ],
    [
      /^(.+?)\s*·\s*参数\s*(\d+)\s*项\s*·\s*指令\s*(\d+)\s*项$/,
      {
        "en-US": (_, id, p, c) => `${id} · ${p} params · ${c} cmds`,
        "ru-RU": (_, id, p, c) => `${id} · пар. ${p} · ком. ${c}`,
      },
    ],
    [
      /^(.+?)\s*·\s*参数\s*(\d+)\s*项$/,
      {
        "en-US": (_, id, p) => `${id} · ${p} params`,
        "ru-RU": (_, id, p) => `${id} · пар. ${p}`,
      },
    ],
    [
      /^(.+?)\s*·\s*指令\s*(\d+)\s*项$/,
      {
        "en-US": (_, id, c) => `${id} · ${c} cmds`,
        "ru-RU": (_, id, c) => `${id} · ком. ${c}`,
      },
    ],
    [
      /^(\d+)\s*项指令\s*·\s*RTU\s*(.+)$/,
      { "en-US": (_, n, r) => `${n} cmds · RTU ${r}`, "ru-RU": (_, n, r) => `Ком.: ${n} · RTU ${r}` },
    ],
    [
      /^未确认\s*(\d+)$/,
      { "en-US": (_, n) => `Unacked ${n}`, "ru-RU": (_, n) => `Неквит. ${n}` },
    ],
    [
      /^对比\s*(\d+)$/,
      { "en-US": (_, n) => `Compare ${n}`, "ru-RU": (_, n) => `Сравн. ${n}` },
    ],
    [
      /^多设备曲线对比（(\d+)\s*项）$/,
      { "en-US": (_, n) => `Multi-Device Trend (${n})`, "ru-RU": (_, n) => `Сравнение кривых (${n})` },
    ],
    [
      /^当前\s*(\d+)\s*项告警$/,
      { "en-US": (_, n) => `${n} active alarms`, "ru-RU": (_, n) => `Аварий: ${n}` },
    ],
    [
      /^定位\s*(\d+\/\d+)：(.+)$/,
      { "en-US": (_, idx, name) => `Match ${idx}: ${name}`, "ru-RU": (_, idx, name) => `Найдено ${idx}: ${name}` },
    ],
    [
      /^未找到匹配设备：(.+)$/,
      { "en-US": (_, kw) => `No device matched: ${kw}`, "ru-RU": (_, kw) => `Не найдено: ${kw}` },
    ],
    [
      /^设定\((.+)\)$/,
      { "en-US": (_, u) => `Set (${u})`, "ru-RU": (_, u) => `Уст. (${u})` },
    ],
    [
      /^正常\s*\(0\)$/,
      { "en-US": () => "Normal (0)", "ru-RU": () => "Норма (0)" },
    ],
    [
      /^异常\s*\((.+)\)$/,
      { "en-US": (_, s) => `Fault (${s})`, "ru-RU": (_, s) => `Сбой (${s})` },
    ],
    [
      /^站址=(.+)$/,
      { "en-US": (_, v) => `Addr=${v}`, "ru-RU": (_, v) => `Адрес=${v}` },
    ],
    [
      /^从站=(.+)$/,
      { "en-US": (_, v) => `Unit=${v}`, "ru-RU": (_, v) => `Слейв=${v}` },
    ],
    [
      /^总召=(.+)$/,
      { "en-US": (_, v) => `GI=${v}`, "ru-RU": (_, v) => `Опрос=${v}` },
    ],
    [
      /^RTU\s*(.+?)\s*批量通信异常$/,
      { "en-US": (_, r) => `RTU ${r} Batch Comm Fault`, "ru-RU": (_, r) => `RTU ${r}: массовый сбой связи` },
    ],
    [
      /^(\d+)\s*台设备$/,
      { "en-US": (_, n) => `${n} devices`, "ru-RU": (_, n) => `${n} устр.` },
    ],
    [
      /^共\s*(\d+)\s*项量测$/,
      { "en-US": (_, n) => `${n} measurements`, "ru-RU": (_, n) => `Всего ${n} изм.` },
    ],
    [
      /^(充电|放电|待机)\s*·\s*(\d+)组$/,
      {
        "en-US": (_, st, n) => `${st === "充电" ? "Chg" : st === "放电" ? "Dis" : "Idle"} · ${n} sets`,
        "ru-RU": (_, st, n) => `${st === "充电" ? "Зар." : st === "放电" ? "Разр." : "Ожид."} · ${n} гр.`,
      },
    ],
    [
      /^(.+?)\s*·\s*上下限$/,
      { "en-US": (_, name) => `${name} · Limits`, "ru-RU": (_, name) => `${name} · Пределы` },
    ],
    [
      /^近\s*(\d+)\s*批$/,
      { "en-US": (_, n) => `Last ${n}`, "ru-RU": (_, n) => `Посл. ${n}` },
    ],
    [
      /^(\d+)\s*类$/,
      { "en-US": (_, n) => `${n} types`, "ru-RU": (_, n) => `${n} типов` },
    ],
    [
      /^(\d+)\s*项$/,
      { "en-US": (_, n) => `${n} items`, "ru-RU": (_, n) => `${n} поз.` },
    ],
    [
      /^(\d+)\s*点$/,
      { "en-US": (_, n) => `${n} pts`, "ru-RU": (_, n) => `${n} точ.` },
    ],
    [
      /^待回执\s*(\d+)$/,
      { "en-US": (_, n) => `Pending ${n}`, "ru-RU": (_, n) => `Ожид. ${n}` },
    ],
    [
      /^(.+?)\s*\(昨日\)$/,
      {
        "en-US": (_, name) => `${translateString(name)} (Yesterday)`,
        "ru-RU": (_, name) => `${translateString(name)} (вчера)`,
      },
    ],
    // 设备标准中文命名前缀自动三语映射，消除中英/中俄混排
    [
      /^(直流断路器|交流断路器|交流柴油发电机|交流风力发电机|交流风电|直流风电|交流光伏发电|交流光伏|直流光伏发电|直流光伏|交流电化学储能|直流电化学储能|电化学储能|风机变流器|储能变流器|光伏变流器|DCAC变流器|交流电制氢|直流燃料电池|储氢罐|盒型开关|交流线路|直流线路|燃料电池直流线路|交流母线|直流母线|交流负荷|直流负荷|交流节点|直流节点|氢能节点)(?:（[^）]*）)?\s*[-#]\s*(\d+)$/,
      {
        "en-US": (_, prefix, num) => {
          const map = {
            "直流断路器": "DC Breaker",
            "交流断路器": "AC Breaker",
            "交流柴油发电机": "AC Diesel Gen",
            "交流风力发电机": "AC Wind Turbine",
            "交流风电": "AC Wind",
            "直流风电": "DC Wind",
            "交流光伏发电": "AC PV Array",
            "交流光伏": "AC PV",
            "直流光伏发电": "DC PV Array",
            "直流光伏": "DC PV",
            "交流电化学储能": "AC BESS",
            "直流电化学储能": "DC BESS",
            "电化学储能": "BESS",
            "风机变流器": "Wind Converter",
            "储能变流器": "BESS Converter",
            "光伏变流器": "PV Converter",
            "DCAC变流器": "DC/AC Converter",
            "交流电制氢": "AC Electrolyzer",
            "直流燃料电池": "DC Fuel Cell",
            "储氢罐": "H₂ Tank",
            "盒型开关": "Box Switch",
            "交流线路": "AC Line",
            "直流线路": "DC Line",
            "燃料电池直流线路": "Fuel Cell DC Line",
            "交流母线": "AC Bus",
            "直流母线": "DC Bus",
            "交流负荷": "AC Load",
            "直流负荷": "DC Load",
            "交流节点": "AC Node",
            "直流节点": "DC Node",
            "氢能节点": "H₂ Node",
          };
          return `${map[prefix] || prefix} #${num}`;
        },
        "ru-RU": (_, prefix, num) => {
          const map = {
            "直流断路器": "Выкл. DC",
            "交流断路器": "Выкл. AC",
            "交流柴油发电机": "Дизель-ген. AC",
            "交流风力发电机": "ВЭУ AC",
            "交流风电": "ВЭУ AC",
            "直流风电": "ВЭУ DC",
            "交流光伏发电": "ФЭС AC",
            "交流光伏": "ФЭС AC",
            "直流光伏发电": "ФЭС DC",
            "直流光伏": "ФЭС DC",
            "交流电化学储能": "СНЭ AC",
            "直流电化学储能": "СНЭ DC",
            "电化学储能": "СНЭ",
            "风机变流器": "Преобр. ВЭУ",
            "储能变流器": "Преобр. СНЭ",
            "光伏变流器": "Преобр. ФЭС",
            "DCAC变流器": "Преобр. DC/AC",
            "交流电制氢": "Электролизёр AC",
            "直流燃料电池": "Топл. элемент DC",
            "储氢罐": "Резервуар H₂",
            "盒型开关": "Короб. выкл.",
            "交流线路": "Линия AC",
            "直流线路": "Линия DC",
            "燃料电池直流线路": "Линия ТЭ DC",
            "交流母线": "Шина AC",
            "直流母线": "Шина DC",
            "交流负荷": "Нагрузка AC",
            "直流负荷": "Нагрузка DC",
            "交流节点": "Узел AC",
            "直流节点": "Узел DC",
            "氢能节点": "Узел H₂",
          };
          return `${map[prefix] || prefix}-${num}`;
        },
      },
    ],
  ];

  let currentTheme = "minimalist-light";
  let currentLang = "zh-CN";
  let isTranslating = false;
  const originalTexts = new WeakMap();
  const originalAttrs = new WeakMap();
  let originalDocTitle = null;

  function normalizeTheme(theme) {
    if (THEMES.includes(theme)) return theme;
    if (theme && Object.prototype.hasOwnProperty.call(LEGACY_THEME_MAP, theme)) {
      return LEGACY_THEME_MAP[theme];
    }
    return "minimalist-light";
  }

  try {
    const savedTheme = localStorage.getItem(THEME_KEY);
    const htmlPreset = document.documentElement?.dataset?.theme;
    if (savedTheme) {
      currentTheme = normalizeTheme(savedTheme);
    } else if (htmlPreset && THEMES.includes(normalizeTheme(htmlPreset))) {
      currentTheme = normalizeTheme(htmlPreset);
    }
    const savedLang = localStorage.getItem(LANG_KEY);
    if (LANGS.includes(savedLang)) currentLang = savedLang;
  } catch (_) {
    // 隐私模式忽略
  }

  function t(key, fallback) {
    const table = I18N_DICT[currentLang] || I18N_DICT["zh-CN"];
    if (Object.prototype.hasOwnProperty.call(table, key)) return table[key];
    if (Object.prototype.hasOwnProperty.call(I18N_DICT["zh-CN"], key)) return I18N_DICT["zh-CN"][key];
    return fallback !== undefined ? fallback : key;
  }

  // 字符串级翻译缓存（按语言分桶，含负缓存避免未命中节点反复扫 99 条正则）
  const translateCache = { "en-US": new Map(), "ru-RU": new Map() };

  function lookupTranslated(lang, trimmed) {
    const cache = translateCache[lang];
    if (cache && cache.has(trimmed)) return cache.get(trimmed);
    const table = I18N_DICT[lang] || {};
    let translated = null;
    if (Object.prototype.hasOwnProperty.call(table, trimmed)) {
      translated = table[trimmed];
    } else if (/[\u4e00-\u9fff]/.test(trimmed)) {
      for (const [regex, builders] of PATTERN_RULES) {
        const match = trimmed.match(regex);
        if (match && builders[lang]) {
          translated = builders[lang](...match);
          break;
        }
      }
    }
    if (cache) {
      if (cache.size > 4000) cache.clear();
      cache.set(trimmed, translated);
    }
    return translated;
  }

  function translateString(raw) {
    if (!raw || currentLang === "zh-CN") return raw;
    const trimmed = raw.trim();
    if (!trimmed) return raw;
    const translated = lookupTranslated(currentLang, trimmed);
    if (translated === null || translated === trimmed) return raw;
    const idx = raw.indexOf(trimmed);
    return raw.slice(0, idx) + translated + raw.slice(idx + trimmed.length);
  }

  function isTranslatableString(trimmed) {
    if (!trimmed) return false;
    return lookupTranslated("en-US", trimmed) !== null;
  }

  function translateTextNode(node) {
    if (!node || node.nodeType !== Node.TEXT_NODE) return;
    const parent = node.parentElement;
    if (!parent || parent.id === "live-clock" || parent.closest("script, style, code, pre, #live-clock, .lb-content, .log-content, #status-json, #schema-json, #ui-lang-select, #ui-theme-select, #ui-prefs-toggle, #ui-prefs-popover, #ui-fullscreen-toggle")) {
      return;
    }
    const raw = node.nodeValue || "";
    const trimmed = raw.trim();
    if (!trimmed) return;
    let entry = originalTexts.get(node);
    // 若业务脚本改写了该文本节点为新中文，刷新原始缓存
    if (!entry || (entry.lastApplied !== undefined && raw !== entry.lastApplied)) {
      if (!isTranslatableString(trimmed)) return;
      entry = { raw, lastApplied: raw };
      originalTexts.set(node, entry);
    }
    const nextValue = currentLang === "zh-CN" ? entry.raw : translateString(entry.raw);
    entry.lastApplied = nextValue;
    if (node.nodeValue !== nextValue) node.nodeValue = nextValue;
    if (currentLang !== "zh-CN" && parent.matches(".nav b, button, th") && !parent.title) {
      parent.title = nextValue.trim();
    }
  }

  function translateElementAttrs(el) {
    if (!el || el.nodeType !== Node.ELEMENT_NODE) return;
    if (el.id === "ui-lang-select" || el.id === "ui-theme-select") return;
    let map = originalAttrs.get(el);
    for (const attr of TRANSLATED_ATTRS) {
      if (attr === "title" && el.hasAttribute("data-i18n-title")) continue;
      if (!el.hasAttribute(attr)) continue;
      const val = el.getAttribute(attr) || "";
      const trimmed = val.trim();
      if (!trimmed) continue;
      let rec = map?.[attr];
      if (!rec || (rec.lastApplied !== undefined && val !== rec.lastApplied)) {
        // 仅当新值包含中文或未曾记录过时更新原始值，避免切语时非中文 title 覆写原始中文。
        if (!isTranslatableString(trimmed) || (rec && !/[\u4e00-\u9fff]/.test(trimmed))) continue;
        if (!map) {
          map = {};
          originalAttrs.set(el, map);
        }
        rec = { raw: val, lastApplied: val };
        map[attr] = rec;
      }
      const nextVal = currentLang === "zh-CN" ? rec.raw : translateString(rec.raw);
      rec.lastApplied = nextVal;
      if (val !== nextVal) el.setAttribute(attr, nextVal);
    }
  }

  function translateDocumentTitle() {
    if (typeof document === "undefined" || !document.title) return;
    if (originalDocTitle === null || (originalDocTitle.lastApplied !== document.title && isTranslatableString(document.title.trim()))) {
      originalDocTitle = { raw: document.title, lastApplied: document.title };
    }
    if (!originalDocTitle) return;
    const nextTitle = currentLang === "zh-CN" ? originalDocTitle.raw : translateString(originalDocTitle.raw);
    originalDocTitle.lastApplied = nextTitle;
    if (document.title !== nextTitle) document.title = nextTitle;
  }

  const perf = { fullScans: 0, incrementalScans: 0, nodesVisited: 0 };

  function translateRoot(root = document.body, { incremental = false } = {}) {
    if (!root) return;
    isTranslating = true;
    try {
      if (incremental) perf.incrementalScans += 1;
      else perf.fullScans += 1;
      if (root === document.body) translateDocumentTitle();
      if (root.nodeType === Node.TEXT_NODE) {
        perf.nodesVisited += 1;
        translateTextNode(root);
        return;
      }
      if (root.nodeType === Node.ELEMENT_NODE) {
        translateElementAttrs(root);
      }
      if (root.querySelectorAll) {
        root.querySelectorAll("[data-i18n]").forEach(el => {
          const key = el.getAttribute("data-i18n");
          if (key) el.textContent = t(key, el.textContent);
        });
        root.querySelectorAll("[data-i18n-title]").forEach(el => {
          const key = el.getAttribute("data-i18n-title");
          if (key) el.title = t(key, el.title);
        });
        root.querySelectorAll("[placeholder], [title], [aria-label]").forEach(translateElementAttrs);
      }
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) {
        perf.nodesVisited += 1;
        translateTextNode(node);
      }
    } finally {
      isTranslating = false;
    }
  }

  function isDarkTheme(theme = currentTheme) {
    return DARK_THEMES.has(theme);
  }

  function updateControls() {
    const langSelect = document.getElementById("ui-lang-select");
    if (langSelect) {
      langSelect.value = currentLang;
      langSelect.setAttribute("aria-label", t("ui.lang.label"));
    }
    const themeSelect = document.getElementById("ui-theme-select");
    if (themeSelect) {
      themeSelect.setAttribute("aria-label", t("ui.theme.label"));
      themeSelect.title = t("ui.theme.label");
      Array.from(themeSelect.options).forEach(opt => {
        opt.textContent = t(`ui.theme.${opt.value}`, opt.value);
      });
      themeSelect.value = currentTheme;
    }
    const langShort = currentLang === "en-US" ? "EN" : (currentLang === "ru-RU" ? "RU" : "中");
    const toggleBtn = document.getElementById("ui-prefs-toggle");
    if (toggleBtn) {
      const codeEl = toggleBtn.querySelector(".ui-prefs-code");
      if (codeEl) codeEl.textContent = langShort;
      const themeName = t(`ui.theme.${currentTheme}`, currentTheme);
      const langName = currentLang === "en-US" ? "English" : (currentLang === "ru-RU" ? "Русский" : "中文");
      toggleBtn.title = `${langName} · ${themeName}`;
      toggleBtn.setAttribute("aria-label", `${t("ui.lang.label")} / ${t("ui.theme.label")}`);
    }
    const pop = document.getElementById("ui-prefs-popover");
    if (pop) {
      const lLbl = pop.querySelector("[data-ui-prefs-lang-lbl]");
      const tLbl = pop.querySelector("[data-ui-prefs-theme-lbl]");
      if (lLbl) lLbl.textContent = t("ui.lang.label");
      if (tLbl) tLbl.textContent = t("ui.theme.label");
      pop.querySelectorAll("[data-ui-lang-btn]").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.uiLangBtn === currentLang);
      });
    }
    const fsBtn = document.getElementById("ui-fullscreen-toggle");
    if (fsBtn) {
      const isFs = Boolean(document.fullscreenElement || document.webkitFullscreenElement);
      fsBtn.classList.toggle("is-active", isFs);
      fsBtn.setAttribute("aria-pressed", String(isFs));
      const fsLabel = translateString(isFs ? "退出全屏" : "全屏显示");
      fsBtn.title = fsLabel;
      fsBtn.setAttribute("aria-label", fsLabel);
      fsBtn.innerHTML = isFs
        ? '<svg class="ui-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"/></svg>'
        : '<svg class="ui-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/></svg>';
    }
  }

  function applyTheme(theme, persist = true) {
    theme = normalizeTheme(theme);
    currentTheme = theme;
    const scheme = isDarkTheme(theme) ? "dark" : "light";
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.colorScheme = scheme;
    if (persist) {
      try { localStorage.setItem(THEME_KEY, theme); } catch (_) { /* ignore */ }
    }
    updateControls();
    document.dispatchEvent(new CustomEvent("scada:theme-change", { detail: { theme, colorScheme: scheme } }));
  }

  function applyLang(lang, persist = true) {
    if (!LANGS.includes(lang)) lang = "zh-CN";
    currentLang = lang;
    document.documentElement.lang = lang;
    if (persist) {
      try { localStorage.setItem(LANG_KEY, lang); } catch (_) { /* ignore */ }
    }
    translateRoot(document.body);
    updateControls();
    document.dispatchEvent(new CustomEvent("scada:lang-change", { detail: { lang } }));
  }

  function mountGlobalControls() {
    if (document.getElementById("ui-global-controls")) return;
    let tools = document.querySelector(".header-tools");
    if (!tools) {
      const header = document.querySelector("body > header");
      if (!header) return;
      tools = document.createElement("div");
      tools.className = "header-tools standalone-header-tools";
      header.append(tools);
    }
    const box = document.createElement("div");
    box.id = "ui-global-controls";
    box.className = "ui-global-controls";

    // 顶栏单一紧凑触发按钮（地球图标 + 主题微光点 + 简码，释放顶栏空间）
    const toggleBtn = document.createElement("button");
    toggleBtn.type = "button";
    toggleBtn.id = "ui-prefs-toggle";
    toggleBtn.className = "ui-prefs-toggle";
    toggleBtn.setAttribute("aria-haspopup", "true");
    toggleBtn.setAttribute("aria-expanded", "false");
    toggleBtn.innerHTML =
      '<svg class="ui-ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>' +
      '<i class="ui-prefs-dot" aria-hidden="true"></i>' +
      '<span class="ui-prefs-code">中</span>';

    // 悬浮偏好面板（挂载至 body 避免被顶栏 overflow 裁切）
    const pop = document.createElement("div");
    pop.id = "ui-prefs-popover";
    pop.className = "ui-prefs-popover";
    pop.hidden = true;

    const langRow = document.createElement("div");
    langRow.className = "ui-prefs-row";
    const langLbl = document.createElement("span");
    langLbl.className = "ui-prefs-lbl";
    langLbl.setAttribute("data-ui-prefs-lang-lbl", "");
    langLbl.textContent = t("ui.lang.label");

    const langSeg = document.createElement("div");
    langSeg.className = "ui-prefs-lang-seg";
    [
      ["zh-CN", "中文"],
      ["en-US", "EN"],
      ["ru-RU", "RU"],
    ].forEach(([code, text]) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "ui-prefs-lang-btn";
      b.dataset.uiLangBtn = code;
      b.textContent = text;
      b.addEventListener("click", () => applyLang(code));
      langSeg.append(b);
    });

    // 保留 #ui-lang-select 兼容脚本/自动化查询
    const select = document.createElement("select");
    select.id = "ui-lang-select";
    select.className = "ui-lang-select ui-prefs-sr";
    select.innerHTML =
      '<option value="zh-CN">中文</option>' +
      '<option value="en-US">English</option>' +
      '<option value="ru-RU">Русский</option>';
    select.value = currentLang;
    select.addEventListener("change", () => applyLang(select.value));
    langRow.append(langLbl, langSeg, select);

    const themeRow = document.createElement("div");
    themeRow.className = "ui-prefs-row";
    const themeLbl = document.createElement("span");
    themeLbl.className = "ui-prefs-lbl";
    themeLbl.setAttribute("data-ui-prefs-theme-lbl", "");
    themeLbl.textContent = t("ui.theme.label");

    const themeSelect = document.createElement("select");
    themeSelect.id = "ui-theme-select";
    themeSelect.className = "ui-theme-select";
    for (const themeId of THEMES) {
      const opt = document.createElement("option");
      opt.value = themeId;
      opt.textContent = t(`ui.theme.${themeId}`, themeId);
      themeSelect.append(opt);
    }
    themeSelect.value = currentTheme;
    themeSelect.addEventListener("change", () => applyTheme(themeSelect.value));
    themeRow.append(themeLbl, themeSelect);

    pop.append(langRow, themeRow);
    document.body.append(pop);

    const positionPopover = () => {
      const r = toggleBtn.getBoundingClientRect();
      const popW = pop.offsetWidth || 216;
      const left = Math.max(8, Math.min(window.innerWidth - popW - 8, r.right - popW));
      const top = Math.min(window.innerHeight - 110, r.bottom + 6);
      pop.style.left = `${left}px`;
      pop.style.top = `${top}px`;
    };
    const closePopover = () => {
      if (pop.hidden) return;
      pop.hidden = true;
      toggleBtn.setAttribute("aria-expanded", "false");
    };
    const openPopover = () => {
      pop.hidden = false;
      toggleBtn.setAttribute("aria-expanded", "true");
      positionPopover();
    };

    toggleBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (pop.hidden) openPopover();
      else closePopover();
    });
    pop.addEventListener("click", (e) => e.stopPropagation());
    document.addEventListener("click", closePopover);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closePopover();
    });
    window.addEventListener("resize", () => {
      if (!pop.hidden) positionPopover();
    });

    // 顶栏最右侧「全屏显示 / 退出全屏」图标按钮（全站每个页面自动生效）
    const fsBtn = document.createElement("button");
    fsBtn.type = "button";
    fsBtn.id = "ui-fullscreen-toggle";
    fsBtn.className = "ui-fullscreen-toggle";
    fsBtn.setAttribute("aria-pressed", "false");
    fsBtn.addEventListener("click", () => {
      const isFs = Boolean(document.fullscreenElement || document.webkitFullscreenElement);
      try {
        if (!isFs) {
          const req = document.documentElement.requestFullscreen || document.documentElement.webkitRequestFullscreen;
          if (req) Promise.resolve(req.call(document.documentElement)).catch(() => {});
        } else {
          const exit = document.exitFullscreen || document.webkitExitFullscreen;
          if (exit) Promise.resolve(exit.call(document)).catch(() => {});
        }
      } catch (_) { /* ignore */ }
    });
    const onFsChange = () => {
      updateControls();
      requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
    };
    document.addEventListener("fullscreenchange", onFsChange);
    document.addEventListener("webkitfullscreenchange", onFsChange);

    box.append(toggleBtn, fsBtn);
    tools.append(box);
    updateControls();
  }

  // 全局快捷操作：按 / 快速聚焦可见搜索框
  document.addEventListener("keydown", event => {
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
    const tag = event.target?.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || event.target?.isContentEditable) return;
    if (document.querySelector("dialog[open]")) return;
    const candidates = document.querySelectorAll('input[type="search"], #point-search, #search, #lb-keyword, #log-search, #keyword');
    for (const input of candidates) {
      if (input.offsetParent !== null && !input.disabled && !input.closest("[hidden]")) {
        event.preventDefault();
        input.focus();
        input.select?.();
        return;
      }
    }
  });

  // 立即在 html 根元素激活主题与明暗属性，避免首屏闪烁
  document.documentElement.dataset.theme = currentTheme;
  document.documentElement.dataset.colorScheme = isDarkTheme(currentTheme) ? "dark" : "light";
  document.documentElement.lang = currentLang;

  let pendingTranslate = false;
  const dirtyNodes = new Set();

  function flushDirtyTranslate() {
    pendingTranslate = false;
    if (currentLang === "zh-CN" || !dirtyNodes.size) {
      dirtyNodes.clear();
      return;
    }
    const batchSet = new Set(dirtyNodes);
    dirtyNodes.clear();
    // 沿 parentNode 向上查 O(N * depth)，替代 O(N^2) 两两 contains()
    const roots = [];
    for (const node of batchSet) {
      if (!node || !node.isConnected) continue;
      let covered = false;
      let p = node.parentNode;
      while (p) {
        if (batchSet.has(p)) {
          covered = true;
          break;
        }
        p = p.parentNode;
      }
      if (!covered) roots.push(node);
    }
    for (const r of roots) {
      translateRoot(r, { incremental: true });
    }
  }

  function scheduleTranslate(mutations) {
    if (isTranslating || currentLang === "zh-CN") return;
    if (Array.isArray(mutations)) {
      for (const m of mutations) {
        if (m.type === "childList") {
          for (const added of m.addedNodes) {
            if (added.nodeType === Node.ELEMENT_NODE || added.nodeType === Node.TEXT_NODE) {
              dirtyNodes.add(added);
            }
          }
        } else if (m.type === "characterData" || m.type === "attributes") {
          if (m.target) dirtyNodes.add(m.target);
        }
      }
    } else if (document.body) {
      dirtyNodes.add(document.body);
    }
    if (!dirtyNodes.size || pendingTranslate) return;
    pendingTranslate = true;
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(flushDirtyTranslate);
    else setTimeout(flushDirtyTranslate, 16);
  }

  function boot() {
    mountGlobalControls();
    applyTheme(currentTheme, false);
    if (currentLang !== "zh-CN") translateRoot(document.body);
    if (document.body && typeof MutationObserver === "function") {
      new MutationObserver(scheduleTranslate).observe(document.body, {
        childList: true,
        subtree: true,
        characterData: true,
        attributes: true,
        attributeFilter: TRANSLATED_ATTRS,
      });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }

  /**
   * 全站共享模态确认框：用于高危/不可逆操作，默认聚焦安全“取消”按钮，确认按钮按危险程度视觉区分。
   */
  function scadaConfirm(message, options = {}) {
    const title = options.title || "请确认操作";
    const confirmText = options.confirmText || "确认";
    const cancelText = options.cancelText || "取消";
    const danger = options.danger !== false;
    if (typeof document === "undefined" || !document.body || typeof document.createElement !== "function") {
      return Promise.resolve(false);
    }
    let dialog = document.getElementById("scada-global-confirm");
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.id = "scada-global-confirm";
      dialog.className = "scada-confirm-dialog";
      dialog.innerHTML =
        '<form method="dialog" class="scada-confirm-form">' +
        '<h3 class="scada-confirm-title"></h3>' +
        '<p class="scada-confirm-body"></p>' +
        '<div class="scada-confirm-actions">' +
        '<button type="button" class="scada-confirm-cancel"></button>' +
        '<button type="submit" class="scada-confirm-ok"></button>' +
        "</div></form>";
      document.body.append(dialog);
    }
    if (typeof dialog.showModal !== "function") {
      return Promise.resolve(false);
    }
    const titleEl = dialog.querySelector(".scada-confirm-title");
    const bodyEl = dialog.querySelector(".scada-confirm-body");
    const cancelBtn = dialog.querySelector(".scada-confirm-cancel");
    const okBtn = dialog.querySelector(".scada-confirm-ok");
    const tr = text => (currentLang === "zh-CN" ? String(text) : translateString(String(text)));
    titleEl.textContent = tr(title);
    bodyEl.textContent = tr(message);
    cancelBtn.textContent = tr(cancelText);
    okBtn.textContent = tr(confirmText);
    okBtn.className = "scada-confirm-ok " + (danger ? "danger" : "primary");

    return new Promise(resolve => {
      let settled = false;
      const done = value => {
        if (settled) return;
        settled = true;
        if (dialog.open) dialog.close();
        resolve(Boolean(value));
      };
      cancelBtn.onclick = () => done(false);
      dialog.oncancel = ev => {
        ev.preventDefault();
        done(false);
      };
      dialog.querySelector(".scada-confirm-form").onsubmit = ev => {
        ev.preventDefault();
        done(true);
      };
      dialog.showModal();
      cancelBtn.focus();
    });
  }

  window.scadaConfirm = scadaConfirm;
  window.scadaI18n = {
    t,
    translateText: translateString,
    translateRoot,
    confirm: scadaConfirm,
    themes: THEMES.slice(),
    langs: LANGS.slice(),
    isDarkTheme,
    getLang: () => currentLang,
    setLang: lang => applyLang(lang, true),
    getTheme: () => currentTheme,
    setTheme: theme => applyTheme(theme, true),
    perfStats: () => ({ ...perf }),
    dict: I18N_DICT,
  };
})();

/* === QINLING_UNIFIED_PREFS_START === */
/* 全平台统一「语言 + 界面风格」偏好切换控件（14 套标准主题 + 中/英/俄三语 + 跨 iframe 联动） */
(function (global) {
  "use strict";

  const THEMES = [
    // 浅色 6 套
    { id: "minimalist-light", group: "light", bg: "#F8FAFC", accent: "#2563EB", zh: "极简明亮", en: "Light", ru: "Светлая" },
    { id: "arctic-frost",     group: "light", bg: "#F0F9FF", accent: "#0284C7", zh: "极地冰霜", en: "Arctic", ru: "Арктика" },
    { id: "warm-paper",       group: "light", bg: "#FAF8F5", accent: "#B45309", zh: "暖纸阅读", en: "Warm", ru: "Тёплая" },
    { id: "slate-daylight",   group: "light", bg: "#F1F5F9", accent: "#4F46E5", zh: "岩灰日光", en: "Daylight", ru: "Дневная" },
    { id: "bento-grid",       group: "light", bg: "#F5F5F7", accent: "#0071E3", zh: "便当网格", en: "Bento", ru: "Бенто" },
    { id: "editorial",        group: "light", bg: "#FDFBF7", accent: "#1C1917", zh: "编辑杂志", en: "Editorial", ru: "Журнал" },
    // 暗色 8 套
    { id: "precision-dark",   group: "dark",  bg: "#0B0F19", accent: "#38BDF8", zh: "精密暗黑", en: "Dark", ru: "Тёмная" },
    { id: "ocean-slate",      group: "dark",  bg: "#0C1929", accent: "#22D3EE", zh: "深海蓝灰", en: "Ocean", ru: "Океан" },
    { id: "nord-dark",        group: "dark",  bg: "#242933", accent: "#88C0D0", zh: "北欧霜夜", en: "Nord", ru: "Норд" },
    { id: "industrial-amber", group: "dark",  bg: "#141210", accent: "#F59E0B", zh: "工业琥珀", en: "Amber", ru: "Янтарь" },
    { id: "glassmorphism",    group: "dark",  bg: "#0F172A", accent: "#60A5FA", zh: "极光毛玻璃", en: "Glass", ru: "Стекло" },
    { id: "sci-fi-cyan",      group: "dark",  bg: "#071022", accent: "#67E8F9", zh: "星际青岚", en: "Sci-Fi Cyan", ru: "Неон-циан" },
    { id: "sci-fi-purple",    group: "dark",  bg: "#090614", accent: "#C084FC", zh: "幻紫星云", en: "Sci-Fi Purple", ru: "Неон-пурпур" },
    { id: "sci-fi-matrix",    group: "dark",  bg: "#06120B", accent: "#34D399", zh: "矩阵翠绿", en: "Matrix", ru: "Матрица" },
  ];

  const THEME_MAP = Object.fromEntries(THEMES.map((t) => [t.id, t]));
  const THEME_ALIASES = {
    "ethereal-scifi": "sci-fi-cyan",
    "ethereal-aurora": "sci-fi-cyan",
    "celestial-aurora": "sci-fi-cyan",
    "celestial-mist": "arctic-frost",
    "sci-fi": "sci-fi-cyan",
    "neo-brutalism": "minimalist-light",
    "nordic-frost": "arctic-frost",
    "blueprint-light": "slate-daylight",
    "obsidian-amber": "industrial-amber",
    "nord-slate": "nord-dark",
    "sci-fi-crimson": "sci-fi-purple",
    "light": "minimalist-light",
    "dark": "precision-dark",
  };

  const LANGS = [
    { id: "zh-CN", label: "中文", code: "中" },
    { id: "en-US", label: "EN",   code: "EN" },
    { id: "ru-RU", label: "RU",   code: "RU" },
  ];

  const LABELS = {
    "zh-CN": { title: "语言与界面风格", light: "浅色", dark: "暗色" },
    "en-US": { title: "Language & Theme", light: "Light", dark: "Dark" },
    "ru-RU": { title: "Язык и тема", light: "Светлые", dark: "Тёмные" },
  };

  function normalizeTheme(id, fallback = "precision-dark") {
    const raw = String(id || "").trim();
    if (THEME_MAP[raw]) return raw;
    if (THEME_ALIASES[raw]) return THEME_ALIASES[raw];
    return THEME_MAP[fallback] ? fallback : "precision-dark";
  }

  function normalizeLang(lang, fallback = "zh-CN") {
    const raw = String(lang || "").trim();
    if (raw === "zh-CN" || raw === "en-US" || raw === "ru-RU") return raw;
    if (raw.toLowerCase().startsWith("en")) return "en-US";
    if (raw.toLowerCase().startsWith("ru")) return "ru-RU";
    if (raw.toLowerCase().startsWith("zh")) return "zh-CN";
    return fallback;
  }

  function ensureStyle() {
    if (document.getElementById("ql-prefs-style")) return;
    const style = document.createElement("style");
    style.id = "ql-prefs-style";
    style.textContent = `
.ql-prefs-mount{display:inline-flex;align-items:center;position:relative;flex-shrink:0}
.ql-prefs-btn{display:inline-flex !important;align-items:center !important;gap:5px !important;height:28px !important;min-height:28px !important;padding:0 8px !important;margin:0 !important;border-radius:6px !important;border:1px solid var(--border-color,rgba(148,163,184,0.26)) !important;background:var(--bg-subtle,rgba(148,163,184,0.12)) !important;color:var(--text-primary,inherit) !important;font:600 12px/1 var(--font-ui,var(--font-sans,"Inter","Microsoft YaHei",system-ui,sans-serif)) !important;cursor:pointer !important;white-space:nowrap !important;box-shadow:none !important;transition:border-color 140ms ease,background 140ms ease,color 140ms ease !important}
.ql-prefs-btn:hover,.ql-prefs-btn[aria-expanded="true"]{border-color:var(--accent,#38BDF8) !important;color:var(--accent,#38BDF8) !important;background:var(--bg-hover,rgba(56,189,248,0.12)) !important}
.ql-prefs-dot{width:8px;height:8px;border-radius:50%;flex-shrink:0;box-shadow:0 0 0 2px rgba(148,163,184,0.22)}
.ql-prefs-globe{width:14px;height:14px;flex-shrink:0;stroke:currentColor;fill:none;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;opacity:.88}
.ql-prefs-code{font-size:11.5px;font-weight:600;letter-spacing:.02em;min-width:14px;text-align:center}
.ql-prefs-caret{width:11px;height:11px;flex-shrink:0;stroke:currentColor;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;opacity:.65;transition:transform 150ms ease}
.ql-prefs-btn[aria-expanded="true"] .ql-prefs-caret{transform:rotate(180deg);opacity:1}
.ql-prefs-pop{position:fixed;z-index:99999;width:276px;max-width:calc(100vw - 16px);padding:8px;border-radius:10px;border:1px solid var(--border-strong,var(--border-color,rgba(148,163,184,0.28)));background:var(--bg-surface-solid,var(--bg-surface,#111827));color:var(--text-primary,#F8FAFC);box-shadow:0 16px 40px rgba(2,6,23,0.42);backdrop-filter:blur(14px);font-family:var(--font-ui,var(--font-sans,"Inter","Microsoft YaHei",system-ui,sans-serif));box-sizing:border-box}
.ql-prefs-pop[hidden]{display:none !important}
.ql-prefs-lang{display:grid;grid-template-columns:repeat(3,1fr);gap:3px;padding:3px;border-radius:7px;background:var(--bg-subtle,rgba(148,163,184,0.12));margin-bottom:8px}
.ql-prefs-lang-btn{height:26px !important;min-height:26px !important;padding:0 4px !important;margin:0 !important;border:0 !important;border-radius:5px !important;background:transparent !important;color:var(--text-secondary,#94A3B8) !important;font:600 12px/1 inherit !important;cursor:pointer !important;box-shadow:none !important;transition:background 120ms ease,color 120ms ease !important}
.ql-prefs-lang-btn:hover{color:var(--text-primary,#F8FAFC) !important;background:rgba(148,163,184,0.14) !important}
.ql-prefs-lang-btn.is-active{background:var(--accent,#38BDF8) !important;color:var(--accent-contrast,#0B0F19) !important}
.ql-prefs-group-lbl{font-size:10.5px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--text-tertiary,var(--text-secondary,#94A3B8));padding:4px 2px 4px;line-height:1.2}
.ql-prefs-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px;margin-bottom:6px}
.ql-prefs-grid:last-of-type{margin-bottom:0}
.ql-prefs-item{display:flex !important;align-items:center !important;gap:6px !important;height:28px !important;min-height:28px !important;padding:0 7px !important;margin:0 !important;border-radius:6px !important;border:1px solid var(--border-color,rgba(148,163,184,0.2)) !important;background:var(--bg-subtle,rgba(148,163,184,0.08)) !important;color:var(--text-primary,#F8FAFC) !important;font:500 11.5px/1 inherit !important;text-align:left !important;cursor:pointer !important;overflow:hidden !important;box-shadow:none !important;transition:border-color 120ms ease,background 120ms ease !important}
.ql-prefs-item:hover{border-color:var(--accent,#38BDF8) !important}
.ql-prefs-item.is-active{border-color:var(--accent,#38BDF8) !important;background:var(--bg-selected,rgba(56,189,248,0.16)) !important;font-weight:600 !important}
.ql-prefs-sw{display:inline-flex;align-items:center;flex-shrink:0;gap:1px}
.ql-prefs-sw i{display:inline-block;width:9px;height:9px;border-radius:50%;border:1px solid rgba(148,163,184,0.35)}
.ql-prefs-sw i:last-child{margin-left:-3px}
.ql-prefs-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:0}
.ql-prefs-foot{margin-top:7px;padding-top:7px;border-top:1px solid var(--border-color,rgba(148,163,184,0.2));display:flex;align-items:center;gap:6px;flex-wrap:wrap}
html[data-ql-embedded="1"] .ql-prefs-mount,
html[data-ql-embedded="1"] #portal-ai-btn,
html[data-ql-embedded="1"] #open-ai-assistant,
html[data-ql-embedded="1"] .pas-ai-trigger-btn,
html[data-ql-embedded="1"] .pas-ai-fab,
html[data-ql-embedded="1"] #topbarAiAssistantBtn,
html[data-ql-embedded="1"] #aiAssistantBtn,
html[data-ql-embedded="1"] #aiFabBtn,
html[data-ql-embedded="1"] #btn-ai-assist,
html[data-ql-embedded="1"] #ai-assistant-fab,
html[data-ql-embedded="1"] #aiFabWrap,
html[data-ql-embedded="1"] #topbar-ai-assistant,
html[data-ql-embedded="1"] .polar-ai-trigger,
html[data-ql-embedded="1"] .polar-ai-fab,
html[data-ql-embedded="1"] #polarAiFab{display:none !important}
`;
    document.head.appendChild(style);
  }

  function detectEmbedded() {
    let embedded = false;
    try { embedded = window.self !== window.top; } catch (_) { embedded = true; }
    if (embedded) document.documentElement.dataset.qlEmbedded = "1";
    else delete document.documentElement.dataset.qlEmbedded;
    return embedded;
  }

  function mount(opts) {
    ensureStyle();
    detectEmbedded();
    const mountEl = typeof opts.mountEl === "string" ? document.querySelector(opts.mountEl) : opts.mountEl;
    if (!mountEl) return null;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "ql-prefs-btn";
    btn.setAttribute("aria-haspopup", "dialog");
    btn.setAttribute("aria-expanded", "false");
    btn.innerHTML =
      '<span class="ql-prefs-dot" aria-hidden="true"></span>' +
      '<svg class="ql-prefs-globe" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>' +
      '<span class="ql-prefs-code">中</span>' +
      '<svg class="ql-prefs-caret" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';

    mountEl.innerHTML = "";
    mountEl.classList.add("ql-prefs-mount");
    mountEl.appendChild(btn);

    const pop = document.createElement("div");
    pop.className = "ql-prefs-pop";
    pop.setAttribute("role", "dialog");
    pop.hidden = true;
    document.body.appendChild(pop);

    const getCurLang = () => normalizeLang(opts.getLang ? opts.getLang() : document.documentElement.lang);
    const getCurTheme = () => normalizeTheme(opts.getTheme ? opts.getTheme() : document.documentElement.getAttribute("data-theme"));

    function themeLabel(t, lang) {
      if (lang === "en-US") return t.en;
      if (lang === "ru-RU") return t.ru;
      return t.zh;
    }

    function render() {
      const lang = getCurLang();
      const theme = getCurTheme();
      const tMeta = THEME_MAP[theme] || THEMES[0];
      const lbl = LABELS[lang] || LABELS["zh-CN"];
      const lObj = LANGS.find((x) => x.id === lang) || LANGS[0];

      btn.title = `${lbl.title} · ${themeLabel(tMeta, lang)} / ${lObj.label}`;
      btn.querySelector(".ql-prefs-dot").style.background = tMeta.accent;
      btn.querySelector(".ql-prefs-code").textContent = lObj.code;

      const lightHtml = THEMES.filter((t) => t.group === "light").map((t) =>
        `<button type="button" class="ql-prefs-item${t.id === theme ? " is-active" : ""}" data-ql-theme="${t.id}" title="${themeLabel(t, lang)}">` +
        `<span class="ql-prefs-sw"><i style="background:${t.bg}"></i><i style="background:${t.accent}"></i></span>` +
        `<span class="ql-prefs-name">${themeLabel(t, lang)}</span></button>`
      ).join("");
      const darkHtml = THEMES.filter((t) => t.group === "dark").map((t) =>
        `<button type="button" class="ql-prefs-item${t.id === theme ? " is-active" : ""}" data-ql-theme="${t.id}" title="${themeLabel(t, lang)}">` +
        `<span class="ql-prefs-sw"><i style="background:${t.bg}"></i><i style="background:${t.accent}"></i></span>` +
        `<span class="ql-prefs-name">${themeLabel(t, lang)}</span></button>`
      ).join("");

      const langHtml = LANGS.map((l) =>
        `<button type="button" class="ql-prefs-lang-btn${l.id === lang ? " is-active" : ""}" data-ql-lang="${l.id}">${l.label}</button>`
      ).join("");

      const foot = typeof opts.renderFooter === "function" ? opts.renderFooter(lang, theme) : "";
      pop.innerHTML =
        `<div class="ql-prefs-lang" role="group" aria-label="Language">${langHtml}</div>` +
        `<div class="ql-prefs-group-lbl">${lbl.light}</div><div class="ql-prefs-grid">${lightHtml}</div>` +
        `<div class="ql-prefs-group-lbl">${lbl.dark}</div><div class="ql-prefs-grid">${darkHtml}</div>` +
        (foot ? `<div class="ql-prefs-foot">${foot}</div>` : "");

      if (typeof opts.onFooterMounted === "function") opts.onFooterMounted(pop, close);
    }

    function position() {
      const r = btn.getBoundingClientRect();
      const popW = 276;
      let left = r.right - popW;
      if (left < 8) left = 8;
      if (left + popW > window.innerWidth - 8) left = Math.max(8, window.innerWidth - popW - 8);
      let top = r.bottom + 6;
      pop.style.left = `${Math.round(left)}px`;
      pop.style.top = `${Math.round(top)}px`;
      const pr = pop.getBoundingClientRect();
      if (pr.bottom > window.innerHeight - 8) {
        top = Math.max(8, r.top - pr.height - 6);
        pop.style.top = `${Math.round(top)}px`;
      }
    }

    function open() {
      render();
      pop.hidden = false;
      btn.setAttribute("aria-expanded", "true");
      position();
    }

    function close() {
      if (pop.hidden) return;
      pop.hidden = true;
      btn.setAttribute("aria-expanded", "false");
    }

    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (pop.hidden) open();
      else close();
    });

    pop.addEventListener("click", (ev) => {
      const lBtn = ev.target?.closest?.("[data-ql-lang]");
      if (lBtn) {
        ev.stopPropagation();
        const nextLang = lBtn.getAttribute("data-ql-lang");
        if (opts.setLang) opts.setLang(nextLang, { source: "user" });
        render();
        return;
      }
      const tBtn = ev.target?.closest?.("[data-ql-theme]");
      if (tBtn) {
        ev.stopPropagation();
        const nextTheme = tBtn.getAttribute("data-ql-theme");
        if (opts.setTheme) opts.setTheme(nextTheme, { source: "user" });
        render();
      }
    });

    document.addEventListener("click", (ev) => {
      if (pop.hidden) return;
      if (!pop.contains(ev.target) && !btn.contains(ev.target)) close();
    });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") close();
    });
    window.addEventListener("resize", () => { if (!pop.hidden) position(); });

    if (opts.listenMessage !== false) {
      window.addEventListener("message", (ev) => {
        const data = ev?.data;
        if (!data || data.type !== "qinling:sync-prefs") return;
        if (data.theme && opts.setTheme) {
          const nt = normalizeTheme(data.theme, getCurTheme());
          if (nt !== getCurTheme()) opts.setTheme(nt, { source: "portal" });
        }
        if (data.lang && opts.setLang) {
          const nl = normalizeLang(data.lang, getCurLang());
          if (nl !== getCurLang()) opts.setLang(nl, { source: "portal" });
        }
        render();
      });
    }

    render();
    return { sync: render, open, close, btn, pop };
  }

  global.QinlingPrefs = { THEMES, THEME_MAP, THEME_ALIASES, LANGS, normalizeTheme, normalizeLang, mount };
})(window);

(function mountScadaFesUnifiedPrefs() {
  function boot() {
    if (!window.QinlingPrefs || !window.scadaI18n) return;
    const box = document.getElementById("ui-global-controls");
    if (!box || box.querySelector(".ql-prefs-mount")) return;
    const oldBtn = document.getElementById("ui-prefs-toggle") || document.getElementById("ui-prefs-trigger");
    const oldPop = document.getElementById("ui-prefs-popover");
    if (oldBtn) oldBtn.style.display = "none";
    if (oldPop) oldPop.style.display = "none";
    const host = document.createElement("div");
    host.className = "ql-prefs-mount";
    box.prepend(host);
    // 兼容旧缓存值（如 ethereal-scifi -> sci-fi-cyan）
    const curT = window.scadaI18n.getTheme();
    const normT = window.QinlingPrefs.normalizeTheme(curT, "sci-fi-cyan");
    if (normT !== curT) window.scadaI18n.setTheme(normT);
    const widget = window.QinlingPrefs.mount({
      mountEl: host,
      getTheme: () => window.scadaI18n.getTheme(),
      setTheme: (next) => window.scadaI18n.setTheme(window.QinlingPrefs.normalizeTheme(next, "sci-fi-cyan")),
      getLang: () => window.scadaI18n.getLang(),
      setLang: (next) => window.scadaI18n.setLang(window.QinlingPrefs.normalizeLang(next, "zh-CN")),
    });
    document.addEventListener("scada:theme-change", () => widget?.sync());
    document.addEventListener("scada:lang-change", () => widget?.sync());
  }
  const schedule = () => {
    boot();
    setTimeout(boot, 120);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", schedule, { once: true });
  else schedule();
})();
/* === QINLING_UNIFIED_PREFS_END === */
