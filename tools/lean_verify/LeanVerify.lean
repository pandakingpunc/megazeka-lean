import Mathlib

theorem lean_verify_smoke (x : ℝ) : 0 ≤ x ^ 2 := by
  positivity
