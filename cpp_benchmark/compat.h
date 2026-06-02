// Compatibility shim: MinGW g++ < 9 lacks a couple of SSE intrinsics that
// recent Eigen uses. Provide them in terms of the long-available equivalents.
// Force-included into every translation unit via `-include compat.h`.
#pragma once
#include <immintrin.h>

#if defined(__GNUC__) && !defined(__clang__) && (__GNUC__ < 9)
static inline __m128i _mm_loadu_si64(const void* p)
{
    return _mm_loadl_epi64(reinterpret_cast<const __m128i*>(p));
}
static inline void _mm_storeu_si64(void* p, __m128i a)
{
    _mm_storel_epi64(reinterpret_cast<__m128i*>(p), a);
}
#endif
