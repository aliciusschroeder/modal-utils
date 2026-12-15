from dataclasses import dataclass
from typing import Literal, Tuple
from enum import Enum

type Support = Literal["No", "Optimized", "Emulated"]
type MemoryType = Literal["GDDR6", "HBM2e", "HBM3e"]

@dataclass(frozen=True)
class GPUConfig:
    name: str
    vram_gb: int
    tflops_fp16: int
    architecture: Literal["turing", "ampere", "ada", "hopper", "blackwell"]
    compute_capability: Tuple[int, int]
    memory_type: MemoryType
    l2_cache_mb: int
    memory_bandwidth_gbps: float

    transformer_engine_version: Literal["none", "1.x", "2.x"]
    supports_flash_attn2: bool

    supports_int4: Support
    supports_fp4: Support
    supports_int8: Support
    supports_fp8: Support
    supports_bf16: Support

class GPUSpecs(Enum):
    B200 = GPUConfig(
        name="B200",
        vram_gb=192,
        tflops_fp16=2250, # not 4500 because that's only with sparsity features
        architecture="blackwell",
        compute_capability=(10, 0),
        memory_type="HBM3e",
        l2_cache_mb=240,
        memory_bandwidth_gbps=13_000,
        transformer_engine_version="2.x",
        supports_int4="Emulated",
        supports_fp4="Optimized",
        supports_int8="Optimized",
        supports_fp8="Optimized",
        supports_bf16="Optimized",
        supports_flash_attn2=True,
    )

    H200 = GPUConfig(
        name="H200",
    )
    
    H100 = GPUConfig(
        name="H100",
    )

    L40S = GPUConfig(
        name="L40S",
        )

    A100_80GB = GPUConfig(
        name="A100-80GB",
        )

    A100_40GB = GPUConfig(
        name="A100-40GB",
        )

    L4 = GPUConfig(
        name="L4",
        )

    A10 = GPUConfig(
        name="A10",
        )

    T4 = GPUConfig(
        name="T4",
        )

    @property
    def config(self) -> GPUConfig:
        return self.value

