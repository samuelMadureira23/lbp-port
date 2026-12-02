# T-247 (kit 2, VM-B, 01/12): pasta com acento quebrava o .rc. O cmake_llvm_rc pre-processa com o clang-cl, que escreve a
# linha '# 1 "...\303\251..."' (UTF-8 em octal), e o llvm-rc pre-processa de novo e recusa. O llvm-rc (LLVM >= 13)
# pre-processa sozinho: a mesma regra que o CMake usa no FASTBuild. Mesmo .res byte a byte (prova de 01/12).
if(CMAKE_RC_COMPILER MATCHES "llvm-rc")
  set(CMAKE_RC_COMPILE_OBJECT "<CMAKE_RC_COMPILER> <DEFINES> -I <SOURCE_DIR> <INCLUDES> <FLAGS> /fo <OBJECT> <SOURCE>")
  set(CMAKE_DEPFILE_FLAGS_RC "")
  set(CMAKE_NINJA_DEP_TYPE_RC "")
endif()
