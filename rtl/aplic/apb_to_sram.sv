// apb_to_sram.sv
// APB to SRAM Protocol Converter
// Converts APB protocol to simple SRAM-like interface

module apb_to_sram (
    input  logic        pclk,
    input  logic        presetn,
    
    // APB interface
    input  logic [31:0] paddr,
    input  logic        pselx,
    input  logic        penable,
    input  logic        pwrite,
    input  logic [31:0] pwdata,
    output logic        pready,
    output logic [31:0] prdata,
    output logic        pslverr,
    
    // SRAM interface
    output logic        sram_req_o,
    output logic        sram_we_o,
    output logic [13:0] sram_addr_o,
    output logic [31:0] sram_wdata_o,
    input  logic        sram_rvalid_i,
    input  logic [31:0] sram_rdata_i
);

    // APB state machine
    typedef enum logic [1:0] {
        IDLE,
        SETUP,
        ACCESS
    } apb_state_e;
    
    apb_state_e apb_state, apb_state_next;
    
    // Address alignment check (must be 32-bit aligned)
    logic addr_aligned;
    assign addr_aligned = (paddr[1:0] == 2'b00);
    
    // Address offset (within 16KB domain)
    assign sram_addr_o = paddr[13:0];
    
    always_ff @(posedge pclk or negedge presetn) begin
        if (!presetn) begin
            apb_state <= IDLE;
        end else begin
            apb_state <= apb_state_next;
        end
    end
    
    always_comb begin
        apb_state_next = apb_state;
        pready = 1'b0;
        pslverr = 1'b0;
        sram_req_o = 1'b0;
        sram_we_o = 1'b0;
        sram_wdata_o = pwdata;
        
        case (apb_state)
            IDLE: begin
                // APB SETUP cycle: just latch the transfer; errors are reported in the ACCESS phase (F-2)
                if (pselx && !penable) begin
                    apb_state_next = SETUP;
                end
            end
            SETUP: begin
                if (pselx && penable) begin
                    if (!addr_aligned) begin
                        // fix (F-2): unaligned address -> pslverr together with pready in the ACCESS phase
                        pslverr = 1'b1;
                        pready = 1'b1;
                        apb_state_next = IDLE;
                    end else begin
                        sram_req_o = 1'b1;
                        sram_we_o = pwrite;
                        apb_state_next = ACCESS;
                    end
                end else begin
                    apb_state_next = IDLE;
                end
            end
            ACCESS: begin
                if (sram_rvalid_i || pwrite) begin
                    // For write, complete immediately
                    // For read, wait for rvalid
                    pready = 1'b1;
                    apb_state_next = IDLE;
                end
            end
        endcase
    end
    
    // Read data output. fix (F-1): prdata must be valid in the same cycle as pready (APB3),
    // so bypass the SRAM data while sram_rvalid_i is high and hold it afterwards.
    logic [31:0] prdata_q;
    always_ff @(posedge pclk or negedge presetn) begin
        if (!presetn) begin
            prdata_q <= '0;
        end else begin
            if (sram_rvalid_i) begin
                prdata_q <= sram_rdata_i;
            end
        end
    end
    assign prdata = sram_rvalid_i ? sram_rdata_i : prdata_q;

endmodule
