// Both the Pages build and the local router use the same company navigation.
export const companyTabs = [
  { id: "info", label: "公司信息" },
  { id: "industry", label: "行业" },
  { id: "valuation", label: "估值&投资" },
  { id: "chat", label: "AI 对话" },
  { id: "notes", label: "我的笔记" },
] as const;

export function companyTab(id?: string) {
  return companyTabs.find(tab => tab.id === id) ?? companyTabs[0];
}
