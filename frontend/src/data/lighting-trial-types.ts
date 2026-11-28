/** 灯光试灯交接视图类型 */

export interface TrialSlip {
  id: number
  展位编号: string
  灯位坐标: string
  控制通道: string
  设定色温: string
  开试色温: string
  实测色温: string
  方案版本: string
  方案来源: string
  关联回路: string
  试灯班组: string
  班次: string
  领用时刻: string
  预计交回时刻: string
  开试时刻: string
  交回时刻: string
  回执编号: string
  状态: string
  冲突原因: string
  可领用时刻: string
  备注说明: string
  可执行动作: string[]
  通道可用: boolean
  关联回路信息: Record<string, string>
  回执完整: boolean
  还能做的试灯: string
}

export interface TrialReceipt {
  id: number
  回执编号: string
  展位编号: string
  控制通道: string
  开试色温: string
  实测色温: string
  交回时刻: string
}

export interface TrialPending {
  id: number
  展位编号: string
  控制通道: string
  设定色温: string
  方案版本: string
  状态: string
  开试色温: string
  可领用时刻: string
  还能做的试灯: string
}

export interface TrialShift {
  班次: string
  试灯班组: string
  回执: TrialReceipt[]
  待试: TrialPending[]
}

export interface TrialChannel {
  展位编号: string
  控制通道: string
  关联回路: string
  状态: string
  占用: {
    试灯交接单: number
    班次: string
    试灯班组: string
    开试色温: string
    设定色温: string
    占用至: string
  } | null
  等待申请: {
    试灯交接单: number
    班次: string
    试灯班组: string
    设定色温: string
    状态: string
    可领用时刻: string
  }[]
}

export interface TrialBoard {
  booth_no: string
  items: TrialSlip[]
  channels: TrialChannel[]
  receipts: TrialSlip[]
  shifts: TrialShift[]
  summary: Record<string, number>
}

export interface TrialActionResult {
  ok: boolean
  message: string
  entry?: TrialSlip
}
