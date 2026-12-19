// aplic_regctl.sv
// Register Control Module. Total sources N=1024; index 0 reserved. All per-source buses [N-1:0].
// Trace_md: domaincfg DM/BE read-only. See Trace_md/TRACE_MD_COMPLIANCE_REPORT.md.

module aplic_regctl #(
    parameter int INTP_SRC_NUM = 1024,  // N = total interrupt sources; index 0 reserved
    parameter int INTP_REG     = INTP_SRC_NUM / 32 + ((INTP_SRC_NUM % 32) != 0),
    parameter int S_DOMAIN_NUM = 2,
    parameter int HARTS_NUM   = 2,
    parameter int IMSIC_EIID  = 2048,
    parameter int DOMAIN_IDX  = 0,  // 0 for M domain, 1+ for S domains
    parameter bit IS_M_DOMAIN = (DOMAIN_IDX == 0)
) (
    input  logic                           clk_i,
    input  logic                           rstn_i,
    
    // SRAM interface (from APB converter)
    input  logic                           sram_req_i,
    input  logic                           sram_we_i,
    input  logic [13:0]                     sram_addr_i,
    input  logic [31:0]                     sram_wdata_i,
    output logic                           sram_rvalid_o,
    output logic [31:0]                     sram_rdata_o,
    
    // Interrupt pending from intp
    input  logic [INTP_REG-1:0][31:0]      ip_i,
    input  logic [INTP_REG-1:0][31:0]      raw_input_i,
    
    // Control signals to intp [N-1:0]; index 0 reserved
    output logic [INTP_REG-1:0][31:0]      setip_o,
    output logic [INTP_SRC_NUM-1:0]        setipnum_o,
    output logic [INTP_REG-1:0][31:0]      clrip_o,
    output logic [INTP_SRC_NUM-1:0]        clripnum_o,
    output logic [INTP_REG-1:0][31:0]      setie_o,
    output logic [INTP_SRC_NUM-1:0]        setienum_o,
    output logic [INTP_REG-1:0][31:0]      clrie_o,
    output logic [INTP_SRC_NUM-1:0]        clrienum_o,
    
    // IE output (for sel module)
    output logic [INTP_REG-1:0][31:0]      ie_o,
    
    // Source configuration [N-1:0]; index 0 reserved; indices 1..1023 = source 1..1023
    output logic [INTP_SRC_NUM-1:0][2:0]   sourcecfg_sm_o,
    output logic [INTP_SRC_NUM-1:0]        sourcecfg_d_o,
    output logic [INTP_SRC_NUM-1:0][9:0]   sourcecfg_child_idx_o,
    output logic [INTP_SRC_NUM-1:0]        sourcecfg_inverted_o,
    
    // Target configuration [N-1:0]; index 0 reserved
    output logic [INTP_SRC_NUM-1:0][13:0]  target_hart_idx_o,
    output logic [INTP_SRC_NUM-1:0][5:0]   target_guest_idx_o,
    output logic [INTP_SRC_NUM-1:0][10:0]  target_eiid_o,
    
    // Domain configuration
    output logic                           domaincfg_ie_o,
    
    // MSI address configuration (M domain only)
    output logic [31:0]                     mmsiaddrcfg_o,
    output logic [31:0]                     mmsiaddrcfgh_o,
    output logic [31:0]                     smsiaddrcfg_o,
    output logic [31:0]                     smsiaddrcfgh_o,
    
    // S domain MSI address from M domain
    input  logic [31:0]                     smsiaddrcfg_i,
    input  logic [31:0]                     smsiaddrcfgh_i,
    
    // GenMSI register
    output logic [16:0]                     genmsi_hart_idx_o,
    output logic [10:0]                     genmsi_eiid_o,
    output logic                           genmsi_write_o,
    input  logic                           genmsi_busy_i
);

    // Register definitions
    // domaincfg: 0x0000  Trace_md: DOMAINCFG_001_*..006_*; IE RW, DM/BE read-only (compliance report).
    logic [31:0] domaincfg;
    
    // sourcecfg [N-1:0]; index 0 reserved
    logic [INTP_SRC_NUM-1:0][31:0] sourcecfg;
    
    // setip: 0x1c00 ~ 0x1c7c
    // setipnum: 0x1cdc
    // setipnum_le: 0x2000
    
    // in_clrip: 0x1d00 ~ 0x1d7c  Trace_md: clear IP, read=raw input (SETIP_*, APLIC_006_002: clear via in_clrip/clripnum not setip/setie)
    // clripnum: 0x1ddc  Trace_md: clear IP by source number
    
    // setie: 0x1e00 ~ 0x1e7c
    // setienum: 0x1edc
    
    // clrie: 0x1f00 ~ 0x1f7c
    // clrienum: 0x1fdc
    
    // mmsiaddrcfg: 0x1bc0 (M domain only)
    logic [31:0] mmsiaddrcfg;
    // mmsiaddrcfgh: 0x1bc4 (M domain only)
    logic [31:0] mmsiaddrcfgh;
    
    // smsiaddrcfg: 0x1bc8 (M domain only, broadcast to S)
    logic [31:0] smsiaddrcfg;
    // smsiaddrcfgh: 0x1bcc (M domain only, broadcast to S)
    logic [31:0] smsiaddrcfgh;
    
    // genmsi: 0x3000
    logic [31:0] genmsi;
    logic        genmsi_busy;
    
    // target [N-1:0]; index 0 reserved
    logic [INTP_SRC_NUM-1:0][31:0] target;
    
    // IE (Interrupt Enable) registers
    logic [INTP_REG-1:0][31:0] ie;
    
    // Write pulse generation [N-1:0]; index 0 reserved
    logic [INTP_REG-1:0][31:0] setip_write;
    logic [INTP_SRC_NUM-1:0]   setipnum_write;
    logic [INTP_REG-1:0][31:0] clrip_write;
    logic [INTP_SRC_NUM-1:0]   clripnum_write;
    logic [INTP_REG-1:0][31:0] setie_write;
    logic [INTP_SRC_NUM-1:0]   setienum_write;
    logic [INTP_REG-1:0][31:0] clrie_write;
    logic [INTP_SRC_NUM-1:0]   clrienum_write;
    logic                       genmsi_write_pulse;
    
    // Address decode
    logic [13:0] addr_offset;
    assign addr_offset = sram_addr_i;
    
    // Register write logic
    always_ff @(posedge clk_i or negedge rstn_i) begin
        if (!rstn_i) begin
            // reserved[31:24]=0x80, IE=0, DM read-only 1 (MSI mode) in every domain, BE read-only 0
            domaincfg <= 32'h8000_0004;  // fix (F-9): S domains forward MSIs, so DM must read 1 (AIA 4.5.1)
            sourcecfg <= '0;
            target   <= '0;
            ie       <= '0;
            mmsiaddrcfg  <= '0;
            mmsiaddrcfgh <= 32'h0070_F000;  // fix (F-5): LHXS=7, LHXW=15 read-only constants
            smsiaddrcfg  <= '0;
            smsiaddrcfgh <= 32'h0070_0000;  // fix (F-5): LHXS=7 read-only constant
            genmsi   <= '0;
            genmsi_busy <= 1'b0;
        end else begin
            // GenMSI busy handling
            if (genmsi_write_pulse && !genmsi_busy) begin
                genmsi_busy <= 1'b1;
            end else if (genmsi_busy_i) begin
                genmsi_busy <= 1'b0;
            end
            
            // Register writes
            if (sram_req_i && sram_we_i) begin
                case (addr_offset)
                    // domaincfg: 0x0000  Trace_md: only IE writable; DM/BE read-only (DOMAINCFG_003_*, 004_*)
                    14'h0000: begin
                        if (IS_M_DOMAIN) begin
                            domaincfg[8] <= sram_wdata_i[8]; // IE
                        end else begin
                            domaincfg[8] <= sram_wdata_i[8]; // IE
                        end
                    end
                    
                    // sourcecfg: 0x0004 ~ 0x0ffc
                    default: begin
                        if (addr_offset >= 14'h0004 && addr_offset <= 14'h0ffc) begin
                            automatic int src_num = ((addr_offset - 14'h0004) >> 2) + 1;  // 1..1023  // portability (F-0): static init would run once
                            if (src_num >= 1 && src_num < INTP_SRC_NUM) begin
                                if (IS_M_DOMAIN) begin
                                    sourcecfg[src_num] <= sram_wdata_i & 32'h0000_0407;  // fix (F-11): D, SM / Child Index bit 0; reserved bits read 0 (AIA 4.5.2)
                                end else begin
                                    sourcecfg[src_num] <= sram_wdata_i & 32'h0000_0007;  // fix (F-11): no child domains, D read-only 0
                                end
                            end
                        end
                        
                        // setip: 0x1c00 ~ 0x1c7c
                        else if (addr_offset >= 14'h1c00 && addr_offset <= 14'h1c7c) begin
                            automatic int reg_idx = (addr_offset - 14'h1c00) >> 2;  // portability (F-0): static init would run once
                            if (reg_idx < INTP_REG) begin
                                // Write to setip register (read returns IP)
                                // IP is set by intp, not here
                            end
                        end
                        
                        // setipnum: 0x1cdc — source number 1..1023 (RTL index = source number)
                        else if (addr_offset == 14'h1cdc) begin
                            // Handled by write pulse (decode in comb block)
                            begin end  // portability (F-0): was void'(0)
                        end
                        
                        // setipnum_le: 0x2000 — same as setipnum
                        else if (addr_offset == 14'h2000) begin
                            begin end  // portability (F-0): was void'(0)
                        end
                        
                        // in_clrip: 0x1d00 ~ 0x1d7c
                        else if (addr_offset >= 14'h1d00 && addr_offset <= 14'h1d7c) begin
                            automatic int reg_idx = (addr_offset - 14'h1d00) >> 2;  // portability (F-0): static init would run once
                            if (reg_idx < INTP_REG) begin
                                // Write to clear IP
                            end
                        end
                        
                        // clripnum: 0x1ddc — source number 1..1023 (RTL index = source number)
                        else if (addr_offset == 14'h1ddc) begin
                            begin end  // portability (F-0): was void'(0)
                        end
                        
                        // setie: 0x1e00 ~ 0x1e7c — spec bit 0 (source 0) ignored
                        else if (addr_offset >= 14'h1e00 && addr_offset <= 14'h1e7c) begin
                            automatic int reg_idx = (addr_offset - 14'h1e00) >> 2;  // portability (F-0): static init would run once
                            if (reg_idx < INTP_REG) begin
                                if (reg_idx == 0)
                                    ie[0] <= ie[0] | {sram_wdata_i[31:1], 1'b0};  // ignore spec bit 0
                                else
                                    ie[reg_idx] <= ie[reg_idx] | sram_wdata_i;
                            end
                        end
                        
                        // setienum: 0x1edc — source number 1..1023 (RTL index = source number)
                        else if (addr_offset == 14'h1edc) begin
                            automatic int source_num = sram_wdata_i[10:0];  // portability (F-0): static init would run once
                            if (source_num >= 1 && source_num < INTP_SRC_NUM) begin
                                automatic int reg_idx = source_num / 32;  // portability (F-0): static init would run once
                                automatic int bit_idx = source_num % 32;  // portability (F-0): static init would run once
                                ie[reg_idx][bit_idx] <= 1'b1;
                            end
                        end
                        
                        // clrie: 0x1f00 ~ 0x1f7c — spec bit 0 (source 0) ignored
                        else if (addr_offset >= 14'h1f00 && addr_offset <= 14'h1f7c) begin
                            automatic int reg_idx = (addr_offset - 14'h1f00) >> 2;  // portability (F-0): static init would run once
                            if (reg_idx < INTP_REG) begin
                                if (reg_idx == 0)
                                    ie[0] <= ie[0] & ~{sram_wdata_i[31:1], 1'b0};  // ignore spec bit 0
                                else
                                    ie[reg_idx] <= ie[reg_idx] & ~sram_wdata_i;
                            end
                        end
                        
                        // clrienum: 0x1fdc — source number 1..1023
                        else if (addr_offset == 14'h1fdc) begin
                            automatic int source_num = sram_wdata_i[10:0];  // portability (F-0): static init would run once
                            if (source_num >= 1 && source_num < INTP_SRC_NUM) begin
                                automatic int reg_idx = source_num / 32;  // portability (F-0): static init would run once
                                automatic int bit_idx = source_num % 32;  // portability (F-0): static init would run once
                                ie[reg_idx][bit_idx] <= 1'b0;
                            end
                        end
                        
                        // mmsiaddrcfg: 0x1bc0 (M domain only)
                        else if (addr_offset == 14'h1bc0 && IS_M_DOMAIN) begin
                            if (!mmsiaddrcfgh[31]) begin // L bit not set
                                mmsiaddrcfg <= sram_wdata_i;
                            end
                        end
                        
                        // mmsiaddrcfgh: 0x1bc4 (M domain only)
                        else if (addr_offset == 14'h1bc4 && IS_M_DOMAIN) begin
                            if (!mmsiaddrcfgh[31]) begin // L bit not set
                                mmsiaddrcfgh <= (sram_wdata_i & 32'h8000_0FFF) | 32'h0070_F000;  // fix (F-5): only L and PPN[11:0] writable
                            end
                        end
                        
                        // smsiaddrcfg: 0x1bc8 (M domain only)
                        else if (addr_offset == 14'h1bc8 && IS_M_DOMAIN) begin
                            if (!mmsiaddrcfgh[31]) begin // L bit not set
                                smsiaddrcfg <= sram_wdata_i;
                            end
                        end
                        
                        // smsiaddrcfgh: 0x1bcc (M domain only)
                        else if (addr_offset == 14'h1bcc && IS_M_DOMAIN) begin
                            if (!mmsiaddrcfgh[31]) begin // L bit not set
                                smsiaddrcfgh <= (sram_wdata_i & 32'h0000_0FFF) | 32'h0070_0000;  // fix (F-5): only PPN[11:0] writable
                            end
                        end
                        
                        // genmsi: 0x3000
                        else if (addr_offset == 14'h3000) begin
                            if (!genmsi_busy) begin
                                genmsi <= sram_wdata_i & 32'hFFFC_07FF;  // reserved [17:12] and [11] read 0
                            end
                        end
                        
                        // target: 0x3004 ~ 0x3ffc
                        else if (addr_offset >= 14'h3004 && addr_offset <= 14'h3ffc) begin
                            automatic int src_num = ((addr_offset - 14'h3004) >> 2) + 1;  // 1..1023  // portability (F-0): static init would run once
                            if (src_num >= 1 && src_num < INTP_SRC_NUM) begin
                                target[src_num] <= sram_wdata_i & (IS_M_DOMAIN ? 32'hFFFC_07FF : 32'hFFFF_F7FF);  // fix (F-8): bit 11 reserved; fix (F-12): Guest Index read-only 0 in M (AIA 4.5.16)
                            end
                        end
                    end
                endcase
            end
        end
    end
    
    // Write pulse generation (one cycle pulse)
    always_comb begin
        setip_write = '0;
        setipnum_write = '0;
        clrip_write = '0;
        clripnum_write = '0;
        setie_write = '0;
        setienum_write = '0;
        clrie_write = '0;
        clrienum_write = '0;
        genmsi_write_pulse = 1'b0;
        
        if (sram_req_i && sram_we_i) begin
            // setip
            if (addr_offset >= 14'h1c00 && addr_offset <= 14'h1c7c) begin
                automatic int reg_idx = (addr_offset - 14'h1c00) >> 2;  // portability (F-0): static init would run once
                if (reg_idx < INTP_REG) begin
                    setip_write[reg_idx] = sram_wdata_i;
                end
            end
            // setipnum / setipnum_le — source number 1..1023 → setipnum_write[source_num]
            else if (addr_offset == 14'h1cdc || addr_offset == 14'h2000) begin
                automatic int source_num = sram_wdata_i[10:0];  // portability (F-0): static init would run once
                if (source_num >= 1 && source_num < INTP_SRC_NUM) begin
                    setipnum_write[source_num] = 1'b1;
                end
            end
            // in_clrip
            else if (addr_offset >= 14'h1d00 && addr_offset <= 14'h1d7c) begin
                automatic int reg_idx = (addr_offset - 14'h1d00) >> 2;  // portability (F-0): static init would run once
                if (reg_idx < INTP_REG) begin
                    clrip_write[reg_idx] = sram_wdata_i;
                end
            end
            // clripnum — source number 1..1023 → clripnum_write[source_num]
            else if (addr_offset == 14'h1ddc) begin
                automatic int source_num = sram_wdata_i[10:0];  // portability (F-0): static init would run once
                if (source_num >= 1 && source_num < INTP_SRC_NUM) begin
                    clripnum_write[source_num] = 1'b1;
                end
            end
            // setie
            else if (addr_offset >= 14'h1e00 && addr_offset <= 14'h1e7c) begin
                automatic int reg_idx = (addr_offset - 14'h1e00) >> 2;  // portability (F-0): static init would run once
                if (reg_idx < INTP_REG) begin
                    setie_write[reg_idx] = sram_wdata_i;
                end
            end
            // setienum — source number 1..1023 → setienum_write[source_num]
            else if (addr_offset == 14'h1edc) begin
                automatic int source_num = sram_wdata_i[10:0];  // portability (F-0): static init would run once
                if (source_num >= 1 && source_num < INTP_SRC_NUM) begin
                    setienum_write[source_num] = 1'b1;
                end
            end
            // clrie
            else if (addr_offset >= 14'h1f00 && addr_offset <= 14'h1f7c) begin
                automatic int reg_idx = (addr_offset - 14'h1f00) >> 2;  // portability (F-0): static init would run once
                if (reg_idx < INTP_REG) begin
                    clrie_write[reg_idx] = sram_wdata_i;
                end
            end
            // clrienum — source number 1..1023 → clrienum_write[source_num]
            else if (addr_offset == 14'h1fdc) begin
                automatic int source_num = sram_wdata_i[10:0];  // portability (F-0): static init would run once
                if (source_num >= 1 && source_num < INTP_SRC_NUM) begin
                    clrienum_write[source_num] = 1'b1;
                end
            end
            // genmsi
            else if (addr_offset == 14'h3000 && !genmsi_busy) begin
                genmsi_write_pulse = 1'b1;
            end
        end
    end
    
    // Register read logic
    always_ff @(posedge clk_i or negedge rstn_i) begin
        if (!rstn_i) begin
            sram_rvalid_o <= 1'b0;
            sram_rdata_o  <= '0;
        end else begin
            sram_rvalid_o <= sram_req_i && !sram_we_i;
            
            if (sram_req_i && !sram_we_i) begin
                case (addr_offset)
                    // domaincfg: 0x0000
                    14'h0000: begin
                        sram_rdata_o <= domaincfg;
                    end
                    
                    // sourcecfg: 0x0004 ~ 0x0ffc
                    default: begin
                        if (addr_offset >= 14'h0004 && addr_offset <= 14'h0ffc) begin
                            automatic int src_num = ((addr_offset - 14'h0004) >> 2) + 1;  // 1..1023  // portability (F-0): static init would run once
                            if (src_num >= 1 && src_num < INTP_SRC_NUM) begin
                                sram_rdata_o <= sourcecfg[src_num];
                            end else begin
                                sram_rdata_o <= '0;
                            end
                        end
                        
                        // setip: 0x1c00 ~ 0x1c7c (read returns IP)
                        else if (addr_offset >= 14'h1c00 && addr_offset <= 14'h1c7c) begin
                            automatic int reg_idx = (addr_offset - 14'h1c00) >> 2;  // portability (F-0): static init would run once
                            if (reg_idx < INTP_REG) begin
                                sram_rdata_o <= ip_i[reg_idx];
                            end else begin
                                sram_rdata_o <= '0;
                            end
                        end
                        
                        // setipnum: 0x1cdc (read returns 0)
                        else if (addr_offset == 14'h1cdc) begin
                            sram_rdata_o <= '0;
                        end
                        
                        // setipnum_le: 0x2000 (read returns 0)
                        else if (addr_offset == 14'h2000) begin
                            sram_rdata_o <= '0;
                        end
                        
                        // setipnum_be: 0x2004 (read returns 0, MSI mode)
                        else if (addr_offset == 14'h2004) begin
                            sram_rdata_o <= '0;
                        end
                        
                        // in_clrip: 0x1d00 ~ 0x1d7c (read returns raw input)
                        else if (addr_offset >= 14'h1d00 && addr_offset <= 14'h1d7c) begin
                            automatic int reg_idx = (addr_offset - 14'h1d00) >> 2;  // portability (F-0): static init would run once
                            if (reg_idx < INTP_REG) begin
                                sram_rdata_o <= raw_input_i[reg_idx];
                            end else begin
                                sram_rdata_o <= '0;
                            end
                        end
                        
                        // clripnum: 0x1ddc (read returns 0)
                        else if (addr_offset == 14'h1ddc) begin
                            sram_rdata_o <= '0;
                        end
                        
                        // setie: 0x1e00 ~ 0x1e7c (read returns IE); spec bit 0 (source 0) = 0
                        else if (addr_offset >= 14'h1e00 && addr_offset <= 14'h1e7c) begin
                            automatic int reg_idx = (addr_offset - 14'h1e00) >> 2;  // portability (F-0): static init would run once
                            if (reg_idx < INTP_REG) begin
                                // fix (F-6): setie[j] bit k is the enable of source 32j+k, no shift
                                if (reg_idx == 0)
                                    sram_rdata_o <= {ie[0][31:1], 1'b0};  // spec bit 0 = 0
                                else
                                    sram_rdata_o <= ie[reg_idx];
                            end else begin
                                sram_rdata_o <= '0;
                            end
                        end
                        
                        // setienum: 0x1edc (read returns 0)
                        else if (addr_offset == 14'h1edc) begin
                            sram_rdata_o <= '0;
                        end
                        
                        // clrie: 0x1f00 ~ 0x1f7c (read returns 0)
                        else if (addr_offset >= 14'h1f00 && addr_offset <= 14'h1f7c) begin
                            sram_rdata_o <= '0;
                        end
                        
                        // clrienum: 0x1fdc (read returns 0)
                        else if (addr_offset == 14'h1fdc) begin
                            sram_rdata_o <= '0;
                        end
                        
                        // mmsiaddrcfg: 0x1bc0
                        else if (addr_offset == 14'h1bc0) begin
                            sram_rdata_o <= IS_M_DOMAIN ? mmsiaddrcfg : '0;
                        end
                        
                        // mmsiaddrcfgh: 0x1bc4
                        else if (addr_offset == 14'h1bc4) begin
                            sram_rdata_o <= IS_M_DOMAIN ? mmsiaddrcfgh : '0;
                        end
                        
                        // smsiaddrcfg: 0x1bc8
                        else if (addr_offset == 14'h1bc8) begin
                            sram_rdata_o <= IS_M_DOMAIN ? smsiaddrcfg : '0;  // fix (F-10): not implemented in S domains, reads 0 (AIA 4.5.4)
                        end
                        
                        // smsiaddrcfgh: 0x1bcc
                        else if (addr_offset == 14'h1bcc) begin
                            sram_rdata_o <= IS_M_DOMAIN ? smsiaddrcfgh : '0;  // fix (F-10): not implemented in S domains, reads 0 (AIA 4.5.4)
                        end
                        
                        // genmsi: 0x3000
                        else if (addr_offset == 14'h3000) begin
                            sram_rdata_o <= {genmsi[31:13], genmsi_busy, genmsi[11:0]};
                        end
                        
                        // target: 0x3004 ~ 0x3ffc
                        else if (addr_offset >= 14'h3004 && addr_offset <= 14'h3ffc) begin
                            automatic int src_num = ((addr_offset - 14'h3004) >> 2) + 1;  // 1..1023  // portability (F-0): static init would run once
                            if (src_num >= 1 && src_num < INTP_SRC_NUM) begin
                                sram_rdata_o <= target[src_num];
                            end else begin
                                sram_rdata_o <= '0;
                            end
                        end
                        
                        // Undefined addresses
                        else begin
                            sram_rdata_o <= '0;
                        end
                    end
                endcase
            end else begin
                sram_rdata_o <= '0;
            end
        end
    end
    
    // To intp: bit 0 (index 0 reserved) forced 0; bits 1..1023 = source 1..1023
    generate
        for (genvar ri = 0; ri < INTP_REG; ri++) begin : gen_setip_out
            for (genvar bi = 0; bi < 32; bi++) begin : gen_setip_bit
                assign setip_o[ri][bi] = (ri == 0 && bi == 0) ? 1'b0 : setip_write[ri][bi];
            end
        end
    endgenerate
    assign setipnum_o = setipnum_write;
    generate
        for (genvar ri = 0; ri < INTP_REG; ri++) begin : gen_clrip_out
            for (genvar bi = 0; bi < 32; bi++) begin : gen_clrip_bit
                assign clrip_o[ri][bi] = (ri == 0 && bi == 0) ? 1'b0 : clrip_write[ri][bi];
            end
        end
    endgenerate
    assign clripnum_o = clripnum_write;
    assign setie_o = setie_write;
    assign setienum_o = setienum_write;
    assign clrie_o = clrie_write;
    assign clrienum_o = clrienum_write;
    
    // Index 0 reserved: drive to 0
    assign sourcecfg_sm_o[0] = 3'b0;
    assign sourcecfg_d_o[0] = 1'b0;
    assign sourcecfg_child_idx_o[0] = 10'b0;
    assign sourcecfg_inverted_o[0] = 1'b0;
    assign target_hart_idx_o[0] = 14'b0;
    assign target_guest_idx_o[0] = 6'b0;
    assign target_eiid_o[0] = 11'b0;
    // Source configuration outputs [N-1:0]; indices 1..1023 = source 1..1023
    generate
        for (genvar i = 1; i < INTP_SRC_NUM; i++) begin : gen_sourcecfg
            assign sourcecfg_sm_o[i] = sourcecfg[i][2:0];
            assign sourcecfg_d_o[i] = sourcecfg[i][10];
            assign sourcecfg_child_idx_o[i] = sourcecfg[i][9:0];
            assign sourcecfg_inverted_o[i] = 1'b0;
        end
    endgenerate
    // Target outputs [N-1:0]
    generate
        for (genvar i = 1; i < INTP_SRC_NUM; i++) begin : gen_target
            assign target_hart_idx_o[i] = target[i][31:18];
            assign target_guest_idx_o[i] = target[i][17:12];
            assign target_eiid_o[i] = target[i][10:0];
        end
    endgenerate
    
    // Domain configuration
    assign domaincfg_ie_o = domaincfg[8];
    
    // MSI address configuration
    assign mmsiaddrcfg_o = mmsiaddrcfg;
    assign mmsiaddrcfgh_o = mmsiaddrcfgh;
    assign smsiaddrcfg_o = IS_M_DOMAIN ? smsiaddrcfg : smsiaddrcfg_i;
    assign smsiaddrcfgh_o = IS_M_DOMAIN ? smsiaddrcfgh : smsiaddrcfgh_i;
    
    // GenMSI outputs
    assign genmsi_hart_idx_o = {3'b0, genmsi[31:18]};  // fix (F-3): hart index is genmsi[31:18]
    assign genmsi_eiid_o = genmsi[10:0];
    assign genmsi_write_o = genmsi_write_pulse;
    // portability (F-0): removed "assign genmsi_busy_i = genmsi_busy;" (drove an input port)
    // ie_o: register view indices 0..1023; index 0 reserved (bit 0 forced 0)
    generate
        for (genvar ri = 0; ri < INTP_REG; ri++) begin : gen_ie_out
            for (genvar bi = 0; bi < 32; bi++) begin : gen_ie_bit
                assign ie_o[ri][bi] = (ri == 0 && bi == 0) ? 1'b0 : ie[ri][bi];
            end
        end
    endgenerate

endmodule
