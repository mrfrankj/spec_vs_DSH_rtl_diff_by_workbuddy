// msi_axi.sv
// MSI AXI4 Interface
// Converts SRAM protocol MSI transactions to AXI4 write transactions

module msi_axi #(
    parameter int AXI_ID_WIDTH   = 4,
    parameter int AXI_ADDR_WIDTH = 64,
    parameter int AXI_DATA_WIDTH = 32
) (
    input  logic                        clk_i,
    input  logic                        rstn_i,
    
    // SRAM interface (from domain)
    input  logic                        sram_req_i,
    input  logic [AXI_ADDR_WIDTH-1:0]   sram_addr_i,
    input  logic [AXI_DATA_WIDTH-1:0]   sram_data_i,
    output logic                        sram_ready_o,
    
    // AXI4 Write Address Channel
    output logic [AXI_ID_WIDTH-1:0]    awid_o,
    output logic [AXI_ADDR_WIDTH-1:0]   awaddr_o,
    output logic [7:0]                  awlen_o,
    output logic [2:0]                  awsize_o,
    output logic [1:0]                  awburst_o,
    output logic                        awlock_o,
    output logic [3:0]                  awcache_o,
    output logic [2:0]                  awprot_o,
    output logic [3:0]                  awqos_o,
    output logic                        awvalid_o,
    input  logic                        awready_i,
    
    // AXI4 Write Data Channel
    output logic [AXI_ID_WIDTH-1:0]    wid_o,
    output logic [AXI_DATA_WIDTH-1:0]   wdata_o,
    output logic [(AXI_DATA_WIDTH/8)-1:0] wstrb_o,
    output logic                        wlast_o,
    output logic                        wvalid_o,
    input  logic                        wready_i,
    
    // AXI4 Write Response Channel
    input  logic [AXI_ID_WIDTH-1:0]    bid_i,
    input  logic [1:0]                  bresp_i,
    input  logic                        bvalid_i,
    output logic                        bready_o
);

    // FIFOs for address and data
    logic                        aw_fifo_wr_en;
    logic                        aw_fifo_rd_en;
    logic                        aw_fifo_full;
    logic                        aw_fifo_empty;
    logic [AXI_ADDR_WIDTH-1:0]  aw_fifo_data;
    
    logic                        w_fifo_wr_en;
    logic                        w_fifo_rd_en;
    logic                        w_fifo_full;
    logic                        w_fifo_empty;
    logic [AXI_DATA_WIDTH-1:0]  w_fifo_data;
    
    // Write to FIFOs when request comes
    assign aw_fifo_wr_en = sram_req_i && !aw_fifo_full;
    assign w_fifo_wr_en  = sram_req_i && !w_fifo_full;
    assign sram_ready_o = sram_req_i && !aw_fifo_full && !w_fifo_full;
    
    msi_fifo #(
        .DEPTH(4),
        .WIDTH(AXI_ADDR_WIDTH)
    ) u_aw_fifo (
        .clk_i(clk_i),
        .rstn_i(rstn_i),
        .wr_en_i(aw_fifo_wr_en),
        .wr_data_i(sram_addr_i),
        .full_o(aw_fifo_full),
        .rd_en_i(aw_fifo_rd_en),
        .rd_data_o(aw_fifo_data),
        .empty_o(aw_fifo_empty),
        .valid_o()
    );
    
    msi_fifo #(
        .DEPTH(4),
        .WIDTH(AXI_DATA_WIDTH)
    ) u_w_fifo (
        .clk_i(clk_i),
        .rstn_i(rstn_i),
        .wr_en_i(w_fifo_wr_en),
        .wr_data_i(sram_data_i),
        .full_o(w_fifo_full),
        .rd_en_i(w_fifo_rd_en),
        .rd_data_o(w_fifo_data),
        .empty_o(w_fifo_empty),
        .valid_o()
    );
    
    // AXI4 Write Address Channel
    // MSI transactions are single writes (burst length = 0, INCR burst)
    assign awid_o     = '0;  // ID is 0 for MSI transactions
    assign awaddr_o   = aw_fifo_data;
    assign awlen_o    = 8'h00;  // Burst length = 1 (awlen = 0)
    assign awsize_o   = 3'b010; // 4 bytes (32-bit data)
    assign awburst_o  = 2'b01;  // INCR burst type
    assign awlock_o   = 1'b0;   // Normal access
    assign awcache_o  = 4'b0000; // Non-cacheable, non-bufferable
    assign awprot_o   = 3'b000; // Normal, secure, data access
    assign awqos_o    = 4'h0;   // No QoS
    assign awvalid_o  = !aw_fifo_empty;
    assign aw_fifo_rd_en = awvalid_o && awready_i;
    
    // AXI4 Write Data Channel
    // W channel cannot go before AW channel
    assign wid_o     = '0;  // ID is 0 for MSI transactions
    assign wdata_o   = w_fifo_data;
    assign wstrb_o   = {(AXI_DATA_WIDTH/8){1'b1}}; // All bytes valid
    assign wlast_o   = 1'b1; // Single beat transaction
    assign wvalid_o  = !w_fifo_empty && !aw_fifo_empty; // Wait for AW to be valid
    assign w_fifo_rd_en = wvalid_o && wready_i;
    
    // AXI4 Write Response Channel
    assign bready_o = 1'b1; // Always ready to accept response

endmodule
