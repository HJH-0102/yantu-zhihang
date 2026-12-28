export const electronicInformationMajors = [
  { code: "085401", value: "新一代电子信息技术（含量子技术等）", shortLabel: "新一代电子信息技术" },
  { code: "085402", value: "通信工程（含宽带网络、移动通信等）", shortLabel: "通信工程" },
  { code: "085403", value: "集成电路工程", shortLabel: "集成电路工程" },
  { code: "085404", value: "计算机技术", shortLabel: "计算机技术" },
  { code: "085405", value: "软件工程", shortLabel: "软件工程" },
  { code: "085406", value: "控制工程", shortLabel: "控制工程" },
  { code: "085407", value: "仪器仪表工程", shortLabel: "仪器仪表工程" },
  { code: "085408", value: "光电信息工程", shortLabel: "光电信息工程" },
  { code: "085409", value: "生物医学工程", shortLabel: "生物医学工程" },
  { code: "085410", value: "人工智能", shortLabel: "人工智能" },
  { code: "085411", value: "大数据技术与工程", shortLabel: "大数据技术与工程" },
  { code: "085412", value: "网络与信息安全", shortLabel: "网络与信息安全" },
] as const;

export const targetRegionOptions = ["华北", "东北", "华东", "华中", "华南", "西南", "西北"] as const;

export const majorSelectOptions = electronicInformationMajors.map((item) => ({
  label: `${item.code} ${item.shortLabel}`,
  value: item.value,
}));

export function majorCode(name: string): string {
  return electronicInformationMajors.find((item) => item.value === name)?.code || "";
}
