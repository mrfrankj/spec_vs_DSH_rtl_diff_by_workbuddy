// aplic_top.sv
// APLIC Top Level Module. Total sources N=1024; index 0 reserved. All per-source buses [N-1:0].
// Address map Rev04: m_domain and s_domain are top-level.

module aplic_top #(
    parameter int M_DOMAIN_BASE_ADDR = 32'h0000_0000,
    parameter int S_DOMAIN_BASE_ADDR = 32'h0100_0000,
    parameter int MSI_MODE           = 1,
    parameter int BIG_ENDIAN         = 0,
    parameter int INTP_SRC_NUM       = 1024,  // N = total interrupt sources; index 0 reserved
    parameter int INTP_REG           = INTP_SRC_NUM / 32 + ((INTP_SRC_NUM % 32) != 0),
    parameter int M_DOMAIN_NUM       = 1,
    parameter int S_DOMAIN_NUM       = 2,
    parameter int HARTS_NUM          = 2,
    parameter int DOMAIN_NUM         = M_DOMAIN_NUM + S_DOMAIN_NUM,
    parameter int IMSIC_EIID         = 2048
) (
    input  logic                           clk_i,
    input  logic                           rstn_i,
    
    // APB interface
    input  logic                           pclk,
    input  logic                           preset,
    input  logic [31:0]                    paddr,
    input  logic                           pselx,
    input  logic                           penable,
    input  logic                           pwrite,
    input  logic [31:0]                    pwdata,
    output logic                           pready,
    output logic [31:0]                   prdata,
    output logic                          pslverr,
    
    // External interrupt sources [N-1:0]; index 0 reserved
    input  logic [INTP_SRC_NUM-1:0]        aplic_intp_src_i,
    
    // AXI4 Write Address Channel
    output logic [3:0]                    awid_o,
    output logic [63:0]                   awaddr_o,
    output logic [7:0]                    awlen_o,
    output logic [2:0]                    awsize_o,
    output logic [1:0]                    awburst_o,
    output logic                          awlock_o,
    output logic [3:0]                    awcache_o,
    output logic [2:0]                    awprot_o,
    output logic [3:0]                    awqos_o,
    output logic                          awvalid_o,
    input  logic                          awready_i,
    
    // AXI4 Write Data Channel
    output logic [3:0]                    wid_o,
    output logic [31:0]                   wdata_o,
    output logic [3:0]                    wstrb_o,
    output logic                          wlast_o,
    output logic                          wvalid_o,
    input  logic                          wready_i,
    
    // AXI4 Write Response Channel
    input  logic [3:0]                    bid_i,
    input  logic [1:0]                    bresp_i,
    input  logic                          bvalid_i,
    output logic                          bready_o,
    
    // AXI4 Read Address Channel (unused, tied to 0)
    output logic [3:0]                    arid_o,
    output logic [63:0]                   araddr_o,
    output logic [7:0]                    arlen_o,
    output logic [2:0]                    arsize_o,
    output logic [1:0]                    arburst_o,
    output logic                          arlock_o,
    output logic [3:0]                    arcache_o,
    output logic [2:0]                    arprot_o,
    output logic [3:0]                    arqos_o,
    output logic                          arvalid_o,
    input  logic                          arready_i,
    
    // AXI4 Read Data Channel (unused, tied to 0)
    input  logic [3:0]                    rid_i,
    input  logic [31:0]                   rdata_i,
    input  logic [1:0]                    rresp_i,
    input  logic                          rlast_i,
    input  logic                          rvalid_i,
    output logic                          rready_o
);

    // Address decode: [31:24] determines M/S domain, [23:14] is S domain index, [13:0] is offset
    logic                                   is_m_domain;
    logic                                   is_s_domain;
    logic [$clog2(S_DOMAIN_NUM)-1:0]        s_domain_idx;
    logic [13:0]                            domain_offset;
    
    assign is_m_domain = (paddr[24] == 1'b0);  // M domain when bit 24 is 0
    assign is_s_domain = (paddr[24] == 1'b1);  // S domain when bit 24 is 1
    assign s_domain_idx = paddr[23:14];
    assign domain_offset = paddr[13:0];
    
    // APB to SRAM converters (one per domain)
    logic [DOMAIN_NUM-1:0]                  sram_req;
    logic [DOMAIN_NUM-1:0]                  sram_we;
    logic [DOMAIN_NUM-1:0][13:0]            sram_addr;
    logic [DOMAIN_NUM-1:0][31:0]            sram_wdata;
    logic [DOMAIN_NUM-1:0]                  sram_rvalid;
    logic [DOMAIN_NUM-1:0][31:0]           sram_rdata;
    
    // APB response signals
    logic                           apb_pready_m;
    logic [31:0]                   apb_prdata_m;
    logic                           apb_pslverr_m;
    logic [S_DOMAIN_NUM-1:0]        apb_pready_s;
    logic [S_DOMAIN_NUM-1:0][31:0]  apb_prdata_s;
    logic [S_DOMAIN_NUM-1:0]        apb_pslverr_s;
    
    // APB to SRAM for M domain
    apb_to_sram u_apb_to_sram_m (
        .pclk(pclk),
        .presetn(preset),
        .paddr(paddr),
        .pselx(pselx && is_m_domain),
        .penable(penable),
        .pwrite(pwrite),
        .pwdata(pwdata),
        .pready(apb_pready_m),
        .prdata(apb_prdata_m),
        .pslverr(apb_pslverr_m),
        .sram_req_o(sram_req[0]),
        .sram_we_o(sram_we[0]),
        .sram_addr_o(sram_addr[0]),
        .sram_wdata_o(sram_wdata[0]),
        .sram_rvalid_i(sram_rvalid[0]),
        .sram_rdata_i(sram_rdata[0])
    );
    
    // APB to SRAM for S domains
    generate
        for (genvar i = 0; i < S_DOMAIN_NUM; i++) begin : gen_apb_to_sram_s
            apb_to_sram u_apb_to_sram_s (
                .pclk(pclk),
                .presetn(preset),
                .paddr(paddr),
                .pselx(pselx && is_s_domain && (s_domain_idx == i)),
                .penable(penable),
                .pwrite(pwrite),
                .pwdata(pwdata),
                .pready(apb_pready_s[i]),
                .prdata(apb_prdata_s[i]),
                .pslverr(apb_pslverr_s[i]),
                .sram_req_o(sram_req[i+1]),
                .sram_we_o(sram_we[i+1]),
                .sram_addr_o(sram_addr[i+1]),
                .sram_wdata_o(sram_wdata[i+1]),
                .sram_rvalid_i(sram_rvalid[i+1]),
                .sram_rdata_i(sram_rdata[i+1])
            );
        end
    endgenerate
    
    // APB response mux
    always_comb begin
        pready = 1'b0;
        prdata = '0;
        pslverr = 1'b0;
        
        if (is_m_domain) begin
            pready = apb_pready_m;
            prdata = apb_prdata_m;
            pslverr = apb_pslverr_m;
        end else if (is_s_domain && s_domain_idx < S_DOMAIN_NUM) begin
            pready = apb_pready_s[s_domain_idx];
            prdata = apb_prdata_s[s_domain_idx];
            pslverr = apb_pslverr_s[s_domain_idx];
        end else begin
            // Invalid address
            pslverr = 1'b1;
            pready = 1'b1;
        end
    end
    
    // M domain MSI address broadcast
    logic [31:0]                           m_smsiaddrcfg;
    logic [31:0]                           m_smsiaddrcfgh;
    
    // M domain
    logic                                   m_msi_req;
    logic [63:0]                           m_msi_addr;
    logic [31:0]                           m_msi_data;
    logic                                   m_msi_valid;
    logic                                   m_msi_ready;
    
    aplic_domain #(
        .INTP_SRC_NUM(INTP_SRC_NUM),
        .INTP_REG(INTP_REG),
        .S_DOMAIN_NUM(S_DOMAIN_NUM),
        .HARTS_NUM(HARTS_NUM),
        .IMSIC_EIID(IMSIC_EIID),
        .DOMAIN_IDX(0),
        .IS_M_DOMAIN(1)
    ) u_m_domain (
        .clk_i(clk_i),
        .rstn_i(rstn_i),
        .aplic_intp_src_i(aplic_intp_src_i),
        .sram_req_i(sram_req[0]),
        .sram_we_i(sram_we[0]),
        .sram_addr_i(sram_addr[0]),
        .sram_wdata_i(sram_wdata[0]),
        .sram_rvalid_o(sram_rvalid[0]),
        .sram_rdata_o(sram_rdata[0]),
        .smsiaddrcfg_i('0),
        .smsiaddrcfgh_i('0),
        .msi_req_o(m_msi_req),
        .msi_addr_o(m_msi_addr),
        .msi_data_o(m_msi_data),
        .msi_valid_o(m_msi_valid),
        .msi_ready_i(m_msi_ready),
        .smsiaddrcfg_o(m_smsiaddrcfg),
        .smsiaddrcfgh_o(m_smsiaddrcfgh)
    );
    
    // S domains
    logic [S_DOMAIN_NUM-1:0]                s_msi_req;
    logic [S_DOMAIN_NUM-1:0][63:0]          s_msi_addr;
    logic [S_DOMAIN_NUM-1:0][31:0]          s_msi_data;
    logic [S_DOMAIN_NUM-1:0]               s_msi_valid;
    logic [S_DOMAIN_NUM-1:0]               s_msi_ready;
    
    generate
        for (genvar i = 0; i < S_DOMAIN_NUM; i++) begin : gen_s_domain
            aplic_domain #(
                .INTP_SRC_NUM(INTP_SRC_NUM),
                .INTP_REG(INTP_REG),
                .S_DOMAIN_NUM(S_DOMAIN_NUM),
                .HARTS_NUM(HARTS_NUM),
                .IMSIC_EIID(IMSIC_EIID),
                .DOMAIN_IDX(i+1),
                .IS_M_DOMAIN(0)
            ) u_s_domain (
                .clk_i(clk_i),
                .rstn_i(rstn_i),
                .aplic_intp_src_i(aplic_intp_src_i),
                .sram_req_i(sram_req[i+1]),
                .sram_we_i(sram_we[i+1]),
                .sram_addr_i(sram_addr[i+1]),
                .sram_wdata_i(sram_wdata[i+1]),
                .sram_rvalid_o(sram_rvalid[i+1]),
                .sram_rdata_o(sram_rdata[i+1]),
                .smsiaddrcfg_i(m_smsiaddrcfg),
                .smsiaddrcfgh_i(m_smsiaddrcfgh),
                .msi_req_o(s_msi_req[i]),
                .msi_addr_o(s_msi_addr[i]),
                .msi_data_o(s_msi_data[i]),
                .msi_valid_o(s_msi_valid[i]),
                .msi_ready_i(s_msi_ready[i]),
                .smsiaddrcfg_o(),
                .smsiaddrcfgh_o()
            );
        end
    endgenerate
    
    // MSI arbiter
    logic                                   arb_msi_req;
    logic [63:0]                           arb_msi_addr;
    logic [31:0]                           arb_msi_data;
    logic                                   arb_msi_valid;
    logic                                   arb_msi_ready;
    
    msi_arbiter #(
        .S_DOMAIN_NUM(S_DOMAIN_NUM)
    ) u_msi_arbiter (
        .clk_i(clk_i),
        .rstn_i(rstn_i),
        .m_msi_req_i(m_msi_req),
        .m_msi_addr_i(m_msi_addr),
        .m_msi_data_i(m_msi_data),
        .m_msi_valid_i(m_msi_valid),
        .m_msi_ready_o(m_msi_ready),
        .s_msi_req_i(s_msi_req),
        .s_msi_addr_i(s_msi_addr),
        .s_msi_data_i(s_msi_data),
        .s_msi_valid_i(s_msi_valid),
        .s_msi_ready_o(s_msi_ready),
        .msi_req_o(arb_msi_req),
        .msi_addr_o(arb_msi_addr),
        .msi_data_o(arb_msi_data),
        .msi_valid_o(arb_msi_valid),
        .msi_ready_i(arb_msi_ready)
    );
    
    // MSI to AXI4 converter
    msi_axi #(
        .AXI_ID_WIDTH(4),
        .AXI_ADDR_WIDTH(64),
        .AXI_DATA_WIDTH(32)
    ) u_msi_axi (
        .clk_i(clk_i),
        .rstn_i(rstn_i),
        .sram_req_i(arb_msi_req),
        .sram_addr_i(arb_msi_addr),
        .sram_data_i(arb_msi_data),
        .sram_ready_o(arb_msi_ready),
        .awid_o(awid_o),
        .awaddr_o(awaddr_o),
        .awlen_o(awlen_o),
        .awsize_o(awsize_o),
        .awburst_o(awburst_o),
        .awlock_o(awlock_o),
        .awcache_o(awcache_o),
        .awprot_o(awprot_o),
        .awqos_o(awqos_o),
        .awvalid_o(awvalid_o),
        .awready_i(awready_i),
        .wid_o(wid_o),
        .wdata_o(wdata_o),
        .wstrb_o(wstrb_o),
        .wlast_o(wlast_o),
        .wvalid_o(wvalid_o),
        .wready_i(wready_i),
        .bid_i(bid_i),
        .bresp_i(bresp_i),
        .bvalid_i(bvalid_i),
        .bready_o(bready_o)
    );
    
    // Unused AXI4 read channels (tied to 0)
    assign arid_o    = 4'h0;
    assign araddr_o  = 64'h0;
    assign arlen_o   = 8'h0;
    assign arsize_o  = 3'b000;
    assign arburst_o = 2'b00;
    assign arlock_o  = 1'b0;
    assign arcache_o = 4'h0;
    assign arprot_o  = 3'b000;
    assign arqos_o   = 4'h0;
    assign arvalid_o = 1'b0;
    assign rready_o  = 1'b0;

endmodule
