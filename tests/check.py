"""Run all independent checks and return nonzero if any suite fails."""
from pathlib import Path
import subprocess,sys
root=Path(__file__).resolve().parents[1]
failed=[]
if not __debug__:raise SystemExit('Run without -O')
for name in 'loop_ranges loops_counted loops_scaled loops_sums wasm gpu packages parity typed direct game_runtime gc_dense dead_objects json_texts runtime_optimization runtime_locality null_fields direct_objects inferred_types wide_loops short_texts list_numbers kept_objects scalar_objects compact_objects range_and_packed_fill bulk_list_copy mobile_frames game_frames_fast fast_paths performance scene_culling modules controls plugins platform_modules foreign ffi_struct ffi_struct_win winx64_suite winarm_suite winarm_dll winarm_ui tagged_heap android_gradle preview subcommands dump linux_project riscv arm32 arm32_ffi embedded_headers embedded_cpp embedded_peripherals embedded_storage embedded_native_net avrc shared_threads cross jvm winabi boot metal'.split():
    print('Checking',name,flush=True)
    if subprocess.run([sys.executable,root/'tests'/(name+'.py')],cwd=root).returncode:
        failed.append(name)
if failed:raise SystemExit('Failed suites: '+', '.join(failed))
print('All suites passed subject to the skips shown above')
