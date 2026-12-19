// aplic_pkg.sv
// APLIC Package — common definitions and types for APLIC modules
//
// Interrupt source indexing (all RTL):
//   - Total number of interrupt sources N = 1024 (parameter INTP_SRC_NUM = 1024).
//   - Index 0 is reserved (ip[0]=0, not used for selection; sourcecfg/target index 0 unused).
//   - Valid sources are indices 1..1023. All per-source buses, registers, and I/O use [N-1:0] = [1023:0].
//
// Source mode (SM) encoding (RISC-V AIA): 0=inactive, 1=detached, 2-3=reserved,
//   4=edge1, 5=edge0, 6=level1, 7=level0. See Trace_md/TRACE_MD_COMPLIANCE_REPORT.md.

package aplic_pkg;

    // Source mode encoding (Trace_md compliance)
    typedef enum logic [2:0] {
        SOURCE_MODE_INACTIVE = 3'd0,
        SOURCE_MODE_DETACHED = 3'd1,
        SOURCE_MODE_RESERVED2 = 3'd2,
        SOURCE_MODE_RESERVED3 = 3'd3,
        SOURCE_MODE_EDGE1     = 3'd4,
        SOURCE_MODE_EDGE0     = 3'd5,
        SOURCE_MODE_LEVEL1    = 3'd6,
        SOURCE_MODE_LEVEL0    = 3'd7
    } source_mode_e;

endpackage
