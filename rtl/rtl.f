# Baseline RTL file list (compile order; packages first), relative to this directory.
#
# Hart CSR block (AIA Chapter 2, plus partial Chapter 3/5/6 support):
aia_csr_pkg.sv
aia_imsic_file.sv
aia_csr.sv
#
# APLIC block (AIA Chapter 4 baseline reused from the existing APLIC implementation):
aplic/aplic_pkg.sv
aplic/msi_fifo.sv
aplic/msi_axi.sv
aplic/msi_arbiter.sv
aplic/apb_to_sram.sv
aplic/aplic_intp.sv
aplic/aplic_sel.sv
aplic/aplic_regctl.sv
aplic/aplic_domain.sv
aplic/aplic_top.sv
