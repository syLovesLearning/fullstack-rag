export interface PkulawPreset {
  key: string
  label: string
  url: string
  defaultTool: string
  sampleQuery: string
  desc: string
}

export const PKULAW_PRESETS: PkulawPreset[] = [
  {
    key: 'law-articles',
    label: '法条正文-语义检索 (search_law_articles)',
    url: 'https://apim-gateway.pkulaw.com/mcp-law-search-service',
    defaultTool: 'search_law_articles',
    sampleQuery: '用人单位解除劳动合同 经济补偿金 计算标准',
    desc: '直接返回具体法条原文 (article_content) 与法条编号，适合本地切片对照',
  },
  {
    key: 'law-titles',
    label: '法规标题-语义检索 (search_laws)',
    url: 'https://apim-gateway.pkulaw.com/mcp-law-search-service',
    defaultTool: 'search_laws',
    sampleQuery: '中华人民共和国劳动合同法',
    desc: '按法规标题语义检索相关法律法规元信息与效力位阶（不返回法条正文）',
  },
  {
    key: 'case-keyword',
    label: '司法案例-关键词检索 (search_cases_by_keyword)',
    url: 'https://apim-gateway.pkulaw.com/mcp-case',
    defaultTool: 'search_cases_by_keyword',
    sampleQuery: '经济性裁员',
    desc: '按案号、标题、案由、当事人、法官、法律依据、审理法院等筛选司法案例',
  },
]

export const PKULAW_FIELD_ZH: Record<string, string> = {
  gid: '北大法宝法规唯一 ID',
  law_title: '所属法律法规标题',
  title: '法规/文书标题',
  article_label: '法条编号文本（如：第四十七条）',
  article_number: '法条数字编号',
  article_content: '法条正文原文',
  doc_no: '发文字号',
  timeliness: '时效性状态（现行有效/废止/已被修改等）',
  effectiveness: '效力位阶（法律/行政法规/部门规章等）',
  issue_department: '制定机关',
  issue_date: '公布日期',
  implementation_date: '施行日期',
  library: '法规库级别（中央 / 地方）',
  citation: '北大法宝权威引用链接',
}