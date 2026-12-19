// aplic_domain.sv
// APLIC Domain Module. Total sources N=1024; index 0 reserved. All per-source buses [N-1:0].
// Integrates intp, regctl, and sel. Trace_md: priority, forwarding, MSI.

module aplic_domain #(
    parameter int INTP_SRC_NUM = 1024,  // N = total interrupt sources; index 0 reserved
    parameter int INTP_REG     = INTP_SRC_NUM / 32 + ((INTP_SRC_NUM % 32) != 0),
    parameter int S_DOMAIN_NUM  = 2,
    parameter int HARTS_NUM     = 2,
    parameter int IMSIC_EIID    = 2048,
    parameter int DOMAIN_IDX    = 0,  // 0 for M domain, 1+ for S domains
    parameter bit IS_M_DOMAIN    = (DOMAIN_IDX == 0)
) (
    input  logic                           clk_i,
    input  logic                           rstn_i,
    
    // External interrupt sources [N-1:0]; index 0 reserved
    input  logic [INTP_SRC_NUM-1:0]        aplic_intp_src_i,
    
    // SRAM interface (from APB converter)
    input  logic                           sram_req_i,
    input  logic                           sram_we_i,
    input  logic [13:0]                    sram_addr_i,
    input  logic [31:0]                    sram_wdata_i,
    output logic                           sram_rvalid_o,
    output logic [31:0]                   sram_rdata_o,
    
    // S domain MSI address from M domain
    input  logic [31:0]                    smsiaddrcfg_i,
    input  logic [31:0]                    smsiaddrcfgh_i,
    
    // MSI output (SRAM protocol)
    output logic                           msi_req_o,
    output logic [63:0]                   msi_addr_o,
    output logic [31:0]                   msi_data_o,
    output logic                          msi_valid_o,
    input  logic                          msi_ready_i,
    
    // MSI address broadcast to S domains (M domain only)
    output logic [31:0]                   smsiaddrcfg_o,
    output logic [31:0]                   smsiaddrcfgh_o
);

    // Internal signals [N-1:0]; index 0 reserved
    logic [INTP_REG-1:0][31:0]            ip;
    logic [INTP_REG-1:0][31:0]            raw_input;
    logic [INTP_REG-1:0][31:0]            setip;
    logic [INTP_SRC_NUM-1:0]              setipnum;
    logic [INTP_REG-1:0][31:0]            clrip;
    logic [INTP_SRC_NUM-1:0]              clripnum;
    logic [INTP_REG-1:0][31:0]            setie;
    logic [INTP_SRC_NUM-1:0]              setienum;
    logic [INTP_REG-1:0][31:0]            clrie;
    logic [INTP_SRC_NUM-1:0]              clrienum;
    logic [INTP_SRC_NUM-1:0][2:0]         sourcecfg_sm;
    logic [INTP_SRC_NUM-1:0]              sourcecfg_d;
    logic [INTP_SRC_NUM-1:0][9:0]         sourcecfg_child_idx;
    logic [INTP_SRC_NUM-1:0]              sourcecfg_inverted;
    logic [INTP_SRC_NUM-1:0][13:0]        target_hart_idx;
    logic [INTP_SRC_NUM-1:0][5:0]         target_guest_idx;
    logic [INTP_SRC_NUM-1:0][10:0]        target_eiid;
    logic                                 domaincfg_ie;
    logic [31:0]                          mmsiaddrcfg;
    logic [31:0]                          mmsiaddrcfgh;
    logic [31:0]                          smsiaddrcfg;
    logic [31:0]                          smsiaddrcfgh;
    logic [16:0]                          genmsi_hart_idx;
    logic [10:0]                          genmsi_eiid;
    logic                                 genmsi_write;
    logic                                 genmsi_busy;
    logic [INTP_SRC_NUM-1:0]              msi_clear;
    
    // IE registers (from regctl, used by sel)
    logic [INTP_REG-1:0][31:0]            ie;
    
    // GenMSI valid signal
    logic                                 genmsi_valid;
    
    // Interrupt Processing Module
    aplic_intp #(
        .INTP_SRC_NUM(INTP_SRC_NUM),
        .INTP_REG(INTP_REG)
    ) u_intp (
        .clk_i(clk_i),
        .rstn_i(rstn_i),
        .aplic_intp_src_i(aplic_intp_src_i),
        .sourcecfg_sm_i(sourcecfg_sm),
        .sourcecfg_inverted_i(sourcecfg_inverted),
        .setip_i(setip),
        .setipnum_i(setipnum),
        .clrip_i(clrip),
        .clripnum_i(clripnum),
        .msi_clear_i(msi_clear),
        .ip_o(ip),
        .raw_input_o(raw_input)
    );
    
    // Register Control Module
    aplic_regctl #(
        .INTP_SRC_NUM(INTP_SRC_NUM),
        .INTP_REG(INTP_REG),
        .S_DOMAIN_NUM(S_DOMAIN_NUM),
        .HARTS_NUM(HARTS_NUM),
        .IMSIC_EIID(IMSIC_EIID),
        .DOMAIN_IDX(DOMAIN_IDX),
        .IS_M_DOMAIN(IS_M_DOMAIN)
    ) u_regctl (
        .clk_i(clk_i),
        .rstn_i(rstn_i),
        .sram_req_i(sram_req_i),
        .sram_we_i(sram_we_i),
        .sram_addr_i(sram_addr_i),
        .sram_wdata_i(sram_wdata_i),
        .sram_rvalid_o(sram_rvalid_o),
        .sram_rdata_o(sram_rdata_o),
        .ip_i(ip),
        .raw_input_i(raw_input),
        .setip_o(setip),
        .setipnum_o(setipnum),
        .clrip_o(clrip),
        .clripnum_o(clripnum),
        .setie_o(setie),
        .setienum_o(setienum),
        .clrie_o(clrie),
        .clrienum_o(clrienum),
        .sourcecfg_sm_o(sourcecfg_sm),
        .sourcecfg_d_o(sourcecfg_d),
        .sourcecfg_child_idx_o(sourcecfg_child_idx),
        .sourcecfg_inverted_o(sourcecfg_inverted),
        .target_hart_idx_o(target_hart_idx),
        .target_guest_idx_o(target_guest_idx),
        .target_eiid_o(target_eiid),
        .domaincfg_ie_o(domaincfg_ie),
        .mmsiaddrcfg_o(mmsiaddrcfg),
        .mmsiaddrcfgh_o(mmsiaddrcfgh),
        .smsiaddrcfg_o(smsiaddrcfg),
        .smsiaddrcfgh_o(smsiaddrcfgh),
        .smsiaddrcfg_i(smsiaddrcfg_i),
        .smsiaddrcfgh_i(smsiaddrcfgh_i),
        .genmsi_hart_idx_o(genmsi_hart_idx),
        .genmsi_eiid_o(genmsi_eiid),
        .genmsi_write_o(genmsi_write),
        .genmsi_busy_i(genmsi_busy),
        .ie_o(ie)
    );
    
    // GenMSI valid generation (one cycle pulse when written)
    always_ff @(posedge clk_i or negedge rstn_i) begin
        if (!rstn_i) begin
            genmsi_valid <= 1'b0;
            genmsi_busy <= 1'b0;
        end else begin
            genmsi_valid <= genmsi_write;
            if (genmsi_write) begin
                genmsi_busy <= 1'b1;
            end else if (msi_ready_i && msi_valid_o) begin
                genmsi_busy <= 1'b0;
            end
        end
    end
    
    // Interrupt Selection Module
    aplic_sel #(
        .INTP_SRC_NUM(INTP_SRC_NUM),
        .INTP_REG(INTP_REG),
        .HARTS_NUM(HARTS_NUM),
        .IMSIC_EIID(IMSIC_EIID),
        .IS_M_DOMAIN(IS_M_DOMAIN)
    ) u_sel (
        .clk_i(clk_i),
        .rstn_i(rstn_i),
        .ip_i(ip),
        .ie_i(ie),
        .domaincfg_ie_i(domaincfg_ie),
        .sourcecfg_d_i(sourcecfg_d),
        .sourcecfg_sm_i(sourcecfg_sm),
        .target_hart_idx_i(target_hart_idx),
        .target_guest_idx_i(target_guest_idx),
        .target_eiid_i(target_eiid),
        .msiaddrcfg_i(IS_M_DOMAIN ? mmsiaddrcfg : smsiaddrcfg),
        .msiaddrcfgh_i(IS_M_DOMAIN ? mmsiaddrcfgh : smsiaddrcfgh),
        .genmsi_valid_i(genmsi_valid),
        .genmsi_hart_idx_i(genmsi_hart_idx),
        .genmsi_eiid_i(genmsi_eiid),
        .msi_req_o(msi_req_o),
        .msi_addr_o(msi_addr_o),
        .msi_data_o(msi_data_o),
        .msi_valid_o(msi_valid_o),
        .msi_ready_i(msi_ready_i),
        .msi_clear_o(msi_clear)
    );
    
    // MSI address broadcast (M domain only)
    assign smsiaddrcfg_o = IS_M_DOMAIN ? smsiaddrcfg : '0;
    assign smsiaddrcfgh_o = IS_M_DOMAIN ? smsiaddrcfgh : '0;

endmodule
