# Spec 与 RTL 差异报告

> 所有结论来自唯一 `spec_rtl_diff_model.json`，由确定性生成器投影到各格式。
> 权威基准：spec 文档（PDF/DOCX/MD/txt）；比对对象：RTL 代码；配套文档仅作实现选择佐证。

## 摘要

- 差异结论：**FAIL**
- spec：`D:\rigoron\Agent_projects\spec_vs_DSH_rtl_diff_by_workbuddy\spec\riscv-interrupts.pdf`（stdlib.pdfminilite，104 页）
- RTL 代码文件：**13** 份；配套文档：**2** 份；实现选择假设：**18** 项
- 比对概念：**44** 项；匹配：**44**；差异：**1**（错误 1 / 警告 0）
- **RTL 潜在 bug：1 处**（spec 明确要求却与 RTL 不一致/缺失；实现选择与尚未确认的推断不计入）

## 13 份 RTL 代码逻辑与 Spec 描述对应明细

> 逐文件列出 RTL 代码逻辑、spec 权威描述与双出处（spec 标 PAGE，RTL 标 FILE:行号）；取值不一致（偏移/数量）另见上节。结论可由两份落盘文本逐字复算。

### `aia_csr_pkg.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| 以 package 常量集中定义 Table 2.1/2.2/2.3 的全部 CSR 编号（机器/监督/管理/VS 及 RV32 高半别名） | Table 2.1 lists both the CSRs added for machine level（PAGE 19 (line 539)） | package aia_csr_pkg;（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:12） | 一致 |
| state-enable 位号常量：bit60=iselect/ireg state，bit59=其它 AIA state，bit58=IMSIC state | three bits of state-enable register mstateen0 control access（PAGE 25 (line 933)） | STATEEN_SELECT = 60;（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:84） | 一致 |
| RV32 高半 CSR（如 midelegh）用于访问对应 64 位寄存器的高 32 位 | high-half CSRs listed in the table allow access to the upper 32 bits（PAGE 19 (line 542)） | CSR_MIDELEGH = 12'h313（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:27） | 一致 |

### `aia_csr.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| miselect 作为间接窗口选择寄存器可写，覆盖 spec 要求的最小范围（无 IMSIC 6-bit 0..0x3F / 有 IMSIC 8-bit 0..0xFF） | miselect is a WARL register, and it must support a minimum range of values（PAGE 19 (line 547)） | ID_MISELECT: miselect_q <= wd[7:0]（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr.sv:1013） | 一致 |
| siselect/sireg 宽度取当前 XLEN 而非 SXLEN：S 模式下按 SXLEN 截断读回数据 | the widths of siselect and sireg are always the current XLEN rather than SXLEN（PAGE 22 (line 744)） | cur_xlen64 = (SXLEN == 64)（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr.sv:349） | 一致 |
| vsiselect/vsireg 宽度取当前 XLEN 而非 VSXLEN：虚拟机模式按 VSXLEN 截断 | the widths of vsiselect and vsireg are always the current XLEN rather than VSXLEN（PAGE 22 (line 766)） | cur_xlen64 = (VSXLEN == 64)（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr.sv:346） | 一致 |
| VS/VU 模式直接访问 vsireg（以及 VU 访问 sireg）产生 virtual instruction exception | A virtual instruction exception is raised for attempts from VS-mode or VU-mode to directly access vsireg（PAGE 23 (line 891)） | (is_VS \|\| is_VU) && (base_id == ID_VSIREG)（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr.sv:721） | 一致 |
| VGEIN 必须是已实现的 guest interrupt file 编号且非零，才允许访问外部中断窗口/vstopei | the number of an implemented guest external interrupt, not zero（PAGE 24 (line 906)） | vgein_valid = HAS_IMSIC && (vgein_i != 6'd0)（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr.sv:360） | 一致 |
| mstateen0 的 bit60/59/58 对低权限模式访问 AIA state 做 illegal 门禁 | three bits of state-enable register mstateen0 control access（PAGE 25 (line 933)） | m_gate_mask = BIT60 \| BIT59（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr.sv:670） | 一致 |
| hstateen0 同样定义三 bit，仅约束 VS/VU 可访问的 state；m 位为 1 而 h 位为 0 时触发 virtual exception | the same three bits are defined also in hypervisor CSR hstateen0（PAGE 26 (line 968)） | h_gate_mask = BIT60（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr.sv:684） | 一致 |
| 无 IMSIC 时 mstateen0 的 bit58 为只读零（写掩码不含 bit58） | If the hart does not have an IMSIC, bit 58 of mstateen0 is read-only zero（PAGE 25 (line 953)） | MSTATEEN_WMASK = HAS_IMSIC ?（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr.sv:100） | 一致 |
| iselect 落在保留区间（0x00–0x2F、0x40–0x6F）时访问 ireg 触发 illegal instruction exception | attempts to access mireg will typically raise an illegal instruction exception（PAGE 20 (line 648)） | eff_sel9 <= 9'h02F（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr.sv:787） | 一致 |
| mtopi/stopi/vstopi 为只读（MRO/SRO/HRO），对它们的写触发 illegal | mtopi Machine top interrupt（PAGE 20 (line 598)） | ro_write = csr_we && csr_read_only(eff_id)（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr.sv:659） | 一致 |

### `aia_imsic_file.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| 为 *iselect/*ireg 的 0x70–0xFF 外部中断窗口提供 IMSIC 中断文件状态（eip/eie 等） | external interrupts (only with an IMSIC)（PAGE 19 (line 555)） | module aia_imsic_file（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_imsic_file.sv:22） | 一致 |
| 间接选择值 0x80–0xBF 映射 eip、0xC0–0xFF 映射 eie 寄存器 | external interrupts (only with an IMSIC)（PAGE 19 (line 555)） | assign is_eip = (sel >= 8'h80)（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_imsic_file.sv:78） | 一致 |

### `aplic_pkg.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| sourcecfg.SM 源模式编码：0=Inactive,1=Detached,4=Edge1,5=Edge0,6=Level1,7=Level0（Table 4.2） | 4 Edge1 Active, edge-sensitive; interrupt asserted on rising edge（PAGE 48 (line 1851)） | SOURCE_MODE_EDGE1 = 3'd4（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_pkg.sv:21） | 一致 |

### `aplic_regctl.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| 以 14 位偏移实现 spec Table 4.1 的寄存器地址译码（domaincfg=0x0000 等） | Table 4.1: The registers of the first 16 KiB（PAGE 45 (line 1732)） | 14'h0000: begin（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:155） | 一致 |
| domaincfg 格式：bits31:24 只读 0x80、bit8 IE、bit2 DM、bit0 BE，复位可写位为 0 | bits 31:24 read-only 0x80（PAGE 46 (line 1767)） | domaincfg <= 32'h8000_0004（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:133） | 一致 |
| domaincfg.IE 是全局使能，仅 IE=1 时才发出/转发挂起且使能的中断 | Bit IE (Interrupt Enable) is a global enable for all active interrupt sources（PAGE 47 (line 1776)） | assign domaincfg_ie_o = domaincfg[8]（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:566） | 一致 |
| sourcecfg 写掩码保留 bit10(D) 与 bits2:0(SM)，其余保留位读 0 | The SM (Source Mode) field is WARL and controls whether the interrupt source is active（PAGE 48 (line 1834)） | sourcecfg[src_num] <= sram_wdata_i & 32'h0000_0407（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:169） | 一致 |
| 写 setipnum 的源号 i 置位该源 pending；非活动源号忽略 | writing 32-bit value i to register setipnum（PAGE 52 (line 2024)） | setipnum_write[source_num] = 1'b1（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:323） | 一致 |
| 读 setie[k] 返回对应源使能位，非实现源（如 bit0）为 0 | A read of a setie register returns the enable bits（PAGE 53 (line 2062)） | sram_rdata_o <= {ie[0][31:1], 1'b0}（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:447） | 一致 |
| 读 clrie[k] 恒返回 0 | A read of a clrie register always returns zero（PAGE 54 (line 2082)） | else if (addr_offset >= 14'h1f00 && addr_offset <= 14'h1f7c)（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:231） | 一致 |
| 读 in_clrip[k] 应返回对应源的 rectified input（经源模式极性修正后的输入） | returns the rectified input values (Section 4.5.2 )（PAGE 53 (line 2036)） | sram_rdata_o <= raw_input_i[reg_idx]（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:430） | 不一致（bug） |

> **为何不一致**：spec 4.5.7 明确 in_clrip 读返回 rectified input（第4.5.2节定义的极性修正值），且非实现源位为 0；RTL 却直接返回 aplic_intp 打包的 raw_input_i（未经 sourcecfg 极性修正的原始输入线 aplic_intp_src_i），与 spec 要求冲突，属 RTL 潜在 bug。
| 写 genmsi 令 Busy 置 1，MSI 发出后清 0；Busy 为 bit12 只读 | a write to genmsi causes Busy to become one (true)（PAGE 55 (line 2128)） | if (genmsi_write_pulse && !genmsi_busy)（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:145） | 一致 |

### `aplic_intp.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| Edge1/Edge0 模式在 rectified input 跳变沿置位 pending | The pending bit is set to one by a low-to-high transition in the rectified input value（PAGE 58 (line 2225)） | assign edge_detect[i] = (sourcecfg_sm_i[i] == 3'd4（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_intp.sv:54） | 一致 |
| MSI 模式下电平源：rectified input 为高时可由 setip/setipnum 置 pending，为低时清 pending | pending bit may also be set by a relevant write to a setip or setipnum register when the rectified input value is high（PAGE 58 (line 2241)） | ip_next[i] = (level_detect[i] && (edge_detect[i] \|\| ip_set[i]))（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_intp.sv:87） | 一致 |

### `aplic_sel.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| MSI 数据取自 target[i].EIID，零扩展到 32 位 | The data for an outgoing MSI write is taken from the EIID field of target（PAGE 62 (line 2422)） | msi_data = {20'h0, target_eiid_i[src_idx]}（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_sel.sv:104） | 一致 |
| 挂起且使能的源中按最低源号优先选中转发 | Interrupt-pending and interrupt-enable bits. For an inactive source（PAGE 44 (line 1666)） | selected_ip[i] = 1'b1（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_sel.sv:74） | 一致 |

### `aplic_domain.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| 单个中断域集成源配置、pending/enable、target 三类每源组件（regctl+intp+sel） | An individual interrupt domain has the following components for each interrupt source（PAGE 44 (line 1660)） | aplic_regctl #(（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_domain.sv:100） | 一致 |

### `aplic_top.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| 顶层地址按位译码区分 M 域与多个 S 域，符合 spec 多中断域结构 | Although an APLIC with multiple interrupt domains may appear to duplicate the per-source state listed above（PAGE 44 (line 1676)） | assign is_m_domain = (paddr[24] == 1'b0)（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_top.sv:92） | 一致 |

### `msi_arbiter.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| 多个中断域的 MSI 经仲裁合流到单一输出端口（M 域优先，按索引仲裁） | In MSI delivery mode , interrupts are forwarded by the APLIC as MSIs to harts（PAGE 47 (line 1783)） | module msi_arbiter（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/msi_arbiter.sv:6） | 一致 |

### `msi_fifo.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| 待发 MSI 以 FIFO 缓冲，按最小延迟发出 | A pending extempore MSI should be sent by the APLIC with minimal delay（PAGE 55 (line 2135)） | module msi_fifo（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/msi_fifo.sv:6） | 一致 |

### `msi_axi.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| MSI 通过 AXI4 写通道发出，32 位数据小端序 | An MSI's 32-bit data is always written in little-endian byte order（PAGE 62 (line 2423)） | module msi_axi（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/msi_axi.sv:6） | 一致 |

### `apb_to_sram.sv`

| 代码逻辑 | Spec 描述（出处） | RTL 实现证据（出处） | 结论 |
|---|---|---|---|
| 控制区仅支持自然对齐的 32 位读写，非对齐访问报错 | Only naturally aligned 32-bit simple reads and writes are supported（PAGE 30 (line 1123)） | assign addr_aligned = (paddr[1:0] == 2'b00)（FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/apb_to_sram.sv:40） | 一致 |

## 概念逐项对照

| 概念 | 类别 | 结论 | spec 值 | RTL 值 | spec 出处 | RTL 出处 |
|---|---|---|---|---|---|---|
| miselect 编号（Table 2.1） | offset | MATCH | 0x350 | 0x350 | PAGE 20 (line 568) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1267 |
| mireg 编号（Table 2.1） | offset | MATCH | 0x351 | 0x351 | PAGE 20 (line 573) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1268 |
| mie 编号（Table 2.1） | offset | MATCH | 0x304 | 0x304 | PAGE 20 (line 579) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1269 |
| mip 编号（Table 2.1） | offset | MATCH | 0x344 | 0x344 | PAGE 20 (line 584) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1270 |
| mtopei 编号（Table 2.1） | offset | MATCH | 0x35C | 0x35C | PAGE 20 (line 589) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1271 |
| mtopi 编号（Table 2.1） | offset | MATCH | 0xFB0 | 0xFB0 | PAGE 20 (line 595) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1272 |
| mideleg 编号（Table 2.1） | offset | MATCH | 0x303 | 0x303 | PAGE 20 (line 601) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1273 |
| mvien 编号（Table 2.1） | offset | MATCH | 0x308 | 0x308 | PAGE 20 (line 606) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1274 |
| mvip 编号（Table 2.1） | offset | MATCH | 0x309 | 0x309 | PAGE 20 (line 611) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1275 |
| midelegh 编号（Table 2.1） | offset | MATCH | 0x313 | 0x313 | PAGE 20 (line 617) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1276 |
| mieh 编号（Table 2.1） | offset | MATCH | 0x314 | 0x314 | PAGE 20 (line 622) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1277 |
| mvienh 编号（Table 2.1） | offset | MATCH | 0x318 | 0x318 | PAGE 20 (line 627) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1278 |
| mviph 编号（Table 2.1） | offset | MATCH | 0x319 | 0x319 | PAGE 20 (line 632) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1279 |
| miph 编号（Table 2.1） | offset | MATCH | 0x354 | 0x354 | PAGE 20 (line 637) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1280 |
| siselect 编号（Table 2.2） | offset | MATCH | 0x150 | 0x150 | PAGE 21 (line 676) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1283 |
| sireg 编号（Table 2.2） | offset | MATCH | 0x151 | 0x151 | PAGE 21 (line 681) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1284 |
| sie 编号（Table 2.2） | offset | MATCH | 0x104 | 0x104 | PAGE 21 (line 687) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1285 |
| sip 编号（Table 2.2） | offset | MATCH | 0x144 | 0x144 | PAGE 21 (line 692) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1286 |
| stopei 编号（Table 2.2） | offset | MATCH | 0x15C | 0x15C | PAGE 21 (line 697) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1287 |
| stopi 编号（Table 2.2） | offset | MATCH | 0xDB0 | 0xDB0 | PAGE 21 (line 703) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1288 |
| sieh 编号（Table 2.2） | offset | MATCH | 0x114 | 0x114 | PAGE 21 (line 709) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1289 |
| siph 编号（Table 2.2） | offset | MATCH | 0x154 | 0x154 | PAGE 21 (line 714) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1290 |
| hideleg 编号（Table 2.3） | offset | MATCH | 0x603 | 0x603 | PAGE 23 (line 779) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1293 |
| hvien 编号（Table 2.3） | offset | MATCH | 0x608 | 0x608 | PAGE 23 (line 784) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1294 |
| hvictl 编号（Table 2.3） | offset | MATCH | 0x609 | 0x609 | PAGE 23 (line 789) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1295 |
| hvip 编号（Table 2.3） | offset | MATCH | 0x645 | 0x645 | PAGE 23 (line 794) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1296 |
| hviprio1 编号（Table 2.3） | offset | MATCH | 0x646 | 0x646 | PAGE 23 (line 799) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1297 |
| hviprio2 编号（Table 2.3） | offset | MATCH | 0x647 | 0x647 | PAGE 23 (line 804) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1298 |
| vsiselect 编号（Table 2.3） | offset | MATCH | 0x250 | 0x250 | PAGE 23 (line 810) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1299 |
| vsireg 编号（Table 2.3） | offset | MATCH | 0x251 | 0x251 | PAGE 23 (line 815) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1300 |
| vsie 编号（Table 2.3） | offset | MATCH | 0x204 | 0x204 | PAGE 23 (line 821) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1301 |
| vsip 编号（Table 2.3） | offset | MATCH | 0x244 | 0x244 | PAGE 23 (line 826) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1302 |
| vstopei 编号（Table 2.3） | offset | MATCH | 0x25C | 0x25C | PAGE 23 (line 831) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1303 |
| vstopi 编号（Table 2.3） | offset | MATCH | 0xEB0 | 0xEB0 | PAGE 23 (line 837) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1304 |
| hidelegh 编号（Table 2.3） | offset | MATCH | 0x613 | 0x613 | PAGE 23 (line 843) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1305 |
| hvienh 编号（Table 2.3） | offset | MATCH | 0x618 | 0x618 | PAGE 23 (line 848) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1306 |
| hviph 编号（Table 2.3） | offset | MATCH | 0x655 | 0x655 | PAGE 23 (line 853) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1307 |
| hviprio1h 编号（Table 2.3） | offset | MATCH | 0x656 | 0x656 | PAGE 23 (line 858) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1308 |
| hviprio2h 编号（Table 2.3） | offset | MATCH | 0x657 | 0x657 | PAGE 23 (line 863) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1309 |
| vsieh 编号（Table 2.3） | offset | MATCH | 0x214 | 0x214 | PAGE 23 (line 868) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1310 |
| vsiph 编号（Table 2.3） | offset | MATCH | 0x254 | 0x254 | PAGE 23 (line 873) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1311 |
| AIA select CSR state-enable 位 | offset | MATCH | 60 | 60 | PAGE 25 (line 935) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1333 |
| 其它 AIA state-enable 位 | offset | MATCH | 59 | 59 | PAGE 25 (line 936) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1334 |
| IMSIC state-enable 位 | offset | MATCH | 58 | 58 | PAGE 25 (line 937) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aia_csr_pkg.sv:1335 |

## 差异清单

| 概念 | 状态 | 级别 | 分类 | 差异说明 |
|---|---|---|---|---|
| 读 in_clrip[k] 应返回对应源的 rectified input（经源模式极性修正后的输入） | VALUE_DIFF | error | 规格要求 | 读 in_clrip[k] 应返回对应源的 rectified input（经源模式极性修正后的输入）：spec(PAGE 53 (line 2036)) 要求「returns the rectified input values (Section 4.5.2 )」；RTL(FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:430) 实现「sram_rdata_o <= raw_input_i[reg_idx]」；spec 4.5.7 明确 in_clrip 读返回 rectified input（第4.5.2节定义的极性修正值），且非实现源位为 0；RTL 却直接返回 aplic_intp 打包的 raw_input_i（未经 sourcecfg 极性修正的原始输入线 aplic_intp_src_i），与 spec 要求冲突，属 RTL 潜在 bug。 |

## RTL 潜在 bug（spec 明确要求却不一致/缺失）

> 每条均为 spec 明确要求却与 RTL 不一致或缺失，spec 为权威基准；
> 已由配套文档声明的实现选择、RTL 有而 spec 未声明的推断不计入。

| 概念 | 状态 | 差异说明 | spec 出处 | RTL 出处 |
|---|---|---|---|---|
| 读 in_clrip[k] 应返回对应源的 rectified input（经源模式极性修正后的输入）（`LOGIC_APLC_INCLRIP_RECTIFIED`） | VALUE_DIFF | 读 in_clrip[k] 应返回对应源的 rectified input（经源模式极性修正后的输入）：spec(PAGE 53 (line 2036)) 要求「returns the rectified input values (Section 4.5.2 )」；RTL(FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:430) 实现「sram_rdata_o <= raw_input_i[reg_idx]」；spec 4.5.7 明确 in_clrip 读返回 rectified input（第4.5.2节定义的极性修正值），且非实现源位为 0；RTL 却直接返回 aplic_intp 打包的 raw_input_i（未经 sourcecfg 极性修正的原始输入线 aplic_intp_src_i），与 spec 要求冲突，属 RTL 潜在 bug。 | PAGE 53 (line 2036) | FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:430 |

## 原文证据（逐字）

### LOGIC_APLC_INCLRIP_RECTIFIED — VALUE_DIFF
- spec[PAGE 53 (line 2036)]：clrip[ 0 ] { in clrip[ 31 ] ) Reading register in clrip[ k ] returns the rectified input values (Section 4.5.2 ) for interrupt sources k \x02 32 through k \x02 32 + 31, while writing in
- RTL[FILE D:/rigoron/Agent_projects/spec_vs_DSH_rtl_diff_by_workbuddy/rtl/aplic/aplic_regctl.sv:430]：if (reg_idx < INTP_REG) begin sram_rdata_o <= raw_input_i[reg_idx]; end else begin sram_rdata_o <= '0;

