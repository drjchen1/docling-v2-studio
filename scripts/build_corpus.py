"""Generate the 10-document math handwriting benchmark corpus with SVG graphs."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = PROJECT_ROOT / "corpus"


def _svg_wrap(width: int, height: int, title: str, body: str) -> str:
    return (
        f'<svg class="math-graph" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{html.escape(title)}">'
        f"<title>{html.escape(title)}</title>"
        f"{body}</svg>"
    )


# ---------------- Clean, hand-copyable SVG graphs ----------------

GRAPH_DOC01 = _svg_wrap(
    420,
    220,
    "Graph of y = x sqrt(1 + x^2) with shaded area from x = 0 to x = sqrt(3)",
    """
    <defs>
      <marker id="arr1" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="currentColor"/>
      </marker>
    </defs>
    <!-- Axes -->
    <line x1="50" y1="185" x2="380" y2="185" stroke="currentColor" stroke-width="1.6" marker-end="url(#arr1)"/>
    <line x1="70" y1="198" x2="70" y2="20" stroke="currentColor" stroke-width="1.6" marker-end="url(#arr1)"/>
    <text x="386" y="190" font-size="14" font-style="italic" fill="currentColor">x</text>
    <text x="64" y="14" font-size="14" font-style="italic" fill="currentColor">y</text>
    <!-- Shaded region from x=0 (70) to x=sqrt(3) (~300) -->
    <path d="M 70 185 Q 170 170 230 120 T 300 45 L 300 185 Z" fill="#3b82f6" fill-opacity="0.16"/>
    <!-- Curve y = x*sqrt(1+x^2) -->
    <path d="M 70 185 Q 170 170 230 120 T 300 45 L 325 22" fill="none" stroke="#1d4ed8" stroke-width="2.4"/>
    <!-- Dashed bound at x = sqrt(3) -->
    <line x1="300" y1="45" x2="300" y2="185" stroke="#1d4ed8" stroke-width="1.4" stroke-dasharray="5,4"/>
    <circle cx="300" cy="45" r="3.5" fill="#1d4ed8"/>
    <text x="64" y="202" font-size="12" fill="currentColor">0</text>
    <text x="285" y="203" font-size="13" fill="currentColor">√3</text>
    <text x="308" y="48" font-size="12" fill="#1d4ed8">(√3, 2√3)</text>
    <text x="155" y="160" font-size="13" fill="#1d4ed8">Area = 7/3</text>
    <text x="195" y="75" font-size="13" font-style="italic" fill="#1d4ed8">y = x√(1 + x²)</text>
    """,
)

GRAPH_DOC02_A = _svg_wrap(
    420,
    210,
    "Comparison of sin(x), linear approximation T1(x) = x, and cubic T3(x) = x - x^3/6",
    """
    <line x1="30" y1="105" x2="395" y2="105" stroke="currentColor" stroke-width="1.4"/>
    <line x1="210" y1="195" x2="210" y2="15" stroke="currentColor" stroke-width="1.4"/>
    <text x="398" y="109" font-size="13" font-style="italic" fill="currentColor">x</text>
    <text x="215" y="22" font-size="13" font-style="italic" fill="currentColor">y</text>
    <!-- Ticks -pi, pi -->
    <line x1="70" y1="100" x2="70" y2="110" stroke="currentColor" stroke-width="1.2"/>
    <line x1="350" y1="100" x2="350" y2="110" stroke="currentColor" stroke-width="1.2"/>
    <text x="58" y="124" font-size="12" fill="currentColor">−π</text>
    <text x="346" y="124" font-size="12" fill="currentColor">π</text>
    <!-- sin(x) -->
    <path d="M 70 105 C 115 185, 165 185, 210 105 C 255 25, 305 25, 350 105" fill="none" stroke="#1d4ed8" stroke-width="2.4"/>
    <!-- T1(x) = x -->
    <line x1="125" y1="190" x2="295" y2="20" stroke="#64748b" stroke-width="1.5" stroke-dasharray="5,4"/>
    <!-- T3(x) = x - x^3/6 -->
    <path d="M 85 185 C 140 165, 175 140, 210 105 C 245 70, 280 45, 335 25" fill="none" stroke="#b91c1c" stroke-width="1.9" stroke-dasharray="8,4"/>
    <text x="305" y="45" font-size="12" fill="#1d4ed8">sin x</text>
    <text x="275" y="22" font-size="12" fill="#64748b">T₁(x) = x</text>
    <text x="310" y="26" font-size="12" fill="#b91c1c">T₃(x)</text>
    """,
)

GRAPH_DOC02_B = _svg_wrap(
    400,
    210,
    "Elliptical level curves of f(x, y) = x^2 + 4y^2 with gradient vector perpendicular at (2, 1)",
    """
    <defs>
      <marker id="arr2" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#b91c1c"/>
      </marker>
    </defs>
    <line x1="30" y1="110" x2="370" y2="110" stroke="currentColor" stroke-width="1.4"/>
    <line x1="200" y1="195" x2="200" y2="20" stroke="currentColor" stroke-width="1.4"/>
    <text x="374" y="114" font-size="13" font-style="italic" fill="currentColor">x</text>
    <text x="206" y="24" font-size="13" font-style="italic" fill="currentColor">y</text>
    <ellipse cx="200" cy="110" rx="55" ry="27" fill="none" stroke="#1d4ed8" stroke-width="1.5"/>
    <ellipse cx="200" cy="110" rx="95" ry="47" fill="none" stroke="#1d4ed8" stroke-width="1.8"/>
    <ellipse cx="200" cy="110" rx="135" ry="67" fill="none" stroke="#1d4ed8" stroke-width="1.5"/>
    <!-- Point (2, 1) on middle ellipse and normal gradient arrow -->
    <circle cx="268" cy="77" r="3.5" fill="#b91c1c"/>
    <line x1="268" y1="77" x2="306" y2="42" stroke="#b91c1c" stroke-width="2.2" marker-end="url(#arr2)"/>
    <text x="310" y="42" font-size="12" font-weight="600" fill="#b91c1c">∇f(2,1) = ⟨4, 8⟩</text>
    <text x="225" y="143" font-size="11" fill="#1d4ed8">c = 1</text>
    <text x="268" y="160" font-size="11" fill="#1d4ed8">c = 8</text>
    <text x="312" y="176" font-size="11" fill="#1d4ed8">c = 16</text>
    """,
)

GRAPH_DOC03 = _svg_wrap(
    400,
    215,
    "Row space and orthogonal null space lines in R^2",
    """
    <defs>
      <marker id="arr3a" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#1d4ed8"/>
      </marker>
      <marker id="arr3b" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#047857"/>
      </marker>
    </defs>
    <line x1="35" y1="115" x2="365" y2="115" stroke="currentColor" stroke-width="1.3"/>
    <line x1="200" y1="200" x2="200" y2="20" stroke="currentColor" stroke-width="1.3"/>
    <text x="370" y="119" font-size="13" font-style="italic" fill="currentColor">x₁</text>
    <text x="206" y="25" font-size="13" font-style="italic" fill="currentColor">x₂</text>
    <!-- Row space line y = x/2 -->
    <line x1="60" y1="185" x2="340" y2="45" stroke="#1d4ed8" stroke-width="1.8" stroke-dasharray="5,4"/>
    <line x1="200" y1="115" x2="290" y2="70" stroke="#1d4ed8" stroke-width="2.5" marker-end="url(#arr3a)"/>
    <!-- Null space line y = -2x -->
    <line x1="158" y1="31" x2="242" y2="199" stroke="#047857" stroke-width="1.8" stroke-dasharray="5,4"/>
    <line x1="200" y1="115" x2="172" y2="59" stroke="#047857" stroke-width="2.5" marker-end="url(#arr3b)"/>
    <!-- Right-angle symbol -->
    <path d="M 211 109 L 205 98 L 194 104" fill="none" stroke="currentColor" stroke-width="1.3"/>
    <text x="294" y="64" font-size="12" fill="#1d4ed8">r = (2, 1) ∈ Row(A)</text>
    <text x="58" y="54" font-size="12" fill="#047857">n = (−1, 2) ∈ Nul(A)</text>
    <text x="242" y="190" font-size="11" fill="currentColor">Row(A) ⊥ Nul(A)</text>
    """,
)

GRAPH_DOC04 = _svg_wrap(
    410,
    215,
    "Eigenvectors v1 and v2 stretched by eigenvalues lambda1 = 3 and lambda2 = 1",
    """
    <defs>
      <marker id="arr4b" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#1d4ed8"/>
      </marker>
      <marker id="arr4r" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#b91c1c"/>
      </marker>
    </defs>
    <line x1="35" y1="145" x2="375" y2="145" stroke="currentColor" stroke-width="1.3"/>
    <line x1="175" y1="200" x2="175" y2="18" stroke="currentColor" stroke-width="1.3"/>
    <!-- Eigendirection 1: (1,1) stretched x3 -->
    <line x1="175" y1="145" x2="310" y2="35" stroke="#1d4ed8" stroke-width="2.2" stroke-dasharray="5,3" marker-end="url(#arr4b)"/>
    <line x1="175" y1="145" x2="220" y2="108" stroke="#1d4ed8" stroke-width="2.8" marker-end="url(#arr4b)"/>
    <!-- Eigendirection 2: (-1,1) unchanged (lambda=1) -->
    <line x1="175" y1="145" x2="120" y2="95" stroke="#b91c1c" stroke-width="2.6" marker-end="url(#arr4r)"/>
    <text x="226" y="114" font-size="12" fill="#1d4ed8">v₁ = (1, 1)</text>
    <text x="282" y="28" font-size="12" font-weight="600" fill="#1d4ed8">Av₁ = 3v₁</text>
    <text x="48" y="88" font-size="12" fill="#b91c1c">v₂ = Av₂ = (−1, 1)</text>
    <text x="378" y="149" font-size="13" font-style="italic" fill="currentColor">x</text>
    <text x="180" y="24" font-size="13" font-style="italic" fill="currentColor">y</text>
    """,
)

GRAPH_DOC05 = _svg_wrap(
    420,
    210,
    "Logistic growth curve y(t) approaching carrying capacity K with equilibrium line",
    """
    <line x1="45" y1="180" x2="385" y2="180" stroke="currentColor" stroke-width="1.5"/>
    <line x1="55" y1="192" x2="55" y2="18" stroke="currentColor" stroke-width="1.5"/>
    <text x="390" y="184" font-size="13" font-style="italic" fill="currentColor">t</text>
    <text x="48" y="14" font-size="13" font-style="italic" fill="currentColor">y</text>
    <!-- Carrying capacity K -->
    <line x1="55" y1="48" x2="375" y2="48" stroke="#b91c1c" stroke-width="1.5" stroke-dasharray="6,4"/>
    <text x="32" y="52" font-size="13" fill="#b91c1c">K</text>
    <!-- K/2 inflection line -->
    <line x1="55" y1="114" x2="210" y2="114" stroke="#64748b" stroke-width="1.1" stroke-dasharray="3,4"/>
    <text x="22" y="118" font-size="11" fill="#64748b">K/2</text>
    <!-- Logistic S-curve -->
    <path d="M 55 156 C 120 152, 165 135, 200 114 C 235 93, 275 56, 370 51" fill="none" stroke="#1d4ed8" stroke-width="2.5"/>
    <!-- Decay from above K -->
    <path d="M 55 24 C 130 34, 220 43, 370 46" fill="none" stroke="#047857" stroke-width="1.8" stroke-dasharray="4,3"/>
    <circle cx="55" cy="156" r="3.5" fill="#1d4ed8"/>
    <circle cx="200" cy="114" r="3.5" fill="#1d4ed8"/>
    <text x="34" y="160" font-size="12" fill="#1d4ed8">y₀</text>
    <text x="210" y="128" font-size="11" fill="#1d4ed8">inflection (max slope)</text>
    <text x="245" y="34" font-size="11" fill="#047857">y₀ &gt; K</text>
    """,
)

GRAPH_DOC06_A = _svg_wrap(
    420,
    200,
    "Underdamped oscillation y(t) = e^{-t} cos(2t) bounded by exponential envelope",
    """
    <line x1="40" y1="105" x2="395" y2="105" stroke="currentColor" stroke-width="1.4"/>
    <line x1="55" y1="188" x2="55" y2="18" stroke="currentColor" stroke-width="1.4"/>
    <text x="398" y="109" font-size="13" font-style="italic" fill="currentColor">t</text>
    <text x="46" y="16" font-size="13" font-style="italic" fill="currentColor">y</text>
    <!-- Envelopes +e^{-at} and -e^{-at} -->
    <path d="M 55 30 Q 150 75 380 100" fill="none" stroke="#b91c1c" stroke-width="1.4" stroke-dasharray="5,4"/>
    <path d="M 55 180 Q 150 135 380 110" fill="none" stroke="#b91c1c" stroke-width="1.4" stroke-dasharray="5,4"/>
    <!-- Damped cosine -->
    <path d="M 55 30 C 80 30, 92 155, 122 155 C 152 155, 165 65, 195 65 C 225 65, 240 132, 270 132 C 295 132, 315 88, 345 88 C 362 88, 372 112, 385 108" fill="none" stroke="#1d4ed8" stroke-width="2.3"/>
    <text x="198" y="48" font-size="12" fill="#b91c1c">±e⁻ᵃᵗ envelope</text>
    <text x="260" y="156" font-size="12" fill="#1d4ed8">y(t) = e⁻ᵗ cos(2t)</text>
    """,
)

GRAPH_DOC06_B = _svg_wrap(
    360,
    210,
    "Spiral sink phase portrait in the (y, y') plane converging to origin",
    """
    <defs>
      <marker id="arr6" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#1d4ed8"/>
      </marker>
    </defs>
    <line x1="30" y1="108" x2="335" y2="108" stroke="currentColor" stroke-width="1.3"/>
    <line x1="180" y1="195" x2="180" y2="18" stroke="currentColor" stroke-width="1.3"/>
    <text x="338" y="112" font-size="13" font-style="italic" fill="currentColor">y</text>
    <text x="186" y="24" font-size="13" font-style="italic" fill="currentColor">y′</text>
    <!-- Inward clockwise spiral -->
    <path d="M 295 108 C 295 170, 95 182, 85 108 C 78 48, 245 42, 250 108 C 254 148, 130 152, 132 108 C 134 78, 212 78, 212 108 C 212 124, 162 124, 165 108" fill="none" stroke="#1d4ed8" stroke-width="2.1" marker-end="url(#arr6)"/>
    <circle cx="180" cy="108" r="3.5" fill="#b91c1c"/>
    <text x="232" y="176" font-size="12" fill="#1d4ed8">spiral sink (α &lt; 0)</text>
    """,
)

GRAPH_DOC07 = _svg_wrap(
    420,
    205,
    "Square wave f(x) on [-pi, pi] with 3-term Fourier sine partial sum S3(x)",
    """
    <line x1="30" y1="105" x2="395" y2="105" stroke="currentColor" stroke-width="1.4"/>
    <line x1="210" y1="190" x2="210" y2="18" stroke="currentColor" stroke-width="1.4"/>
    <text x="398" y="109" font-size="13" font-style="italic" fill="currentColor">x</text>
    <text x="216" y="24" font-size="13" font-style="italic" fill="currentColor">y</text>
    <!-- Square wave: -1 on (-pi, 0), +1 on (0, pi) -->
    <line x1="65" y1="160" x2="210" y2="160" stroke="#1d4ed8" stroke-width="2.4"/>
    <line x1="210" y1="50" x2="355" y2="50" stroke="#1d4ed8" stroke-width="2.4"/>
    <circle cx="210" cy="160" r="3.5" fill="white" stroke="#1d4ed8" stroke-width="1.8"/>
    <circle cx="210" cy="50" r="3.5" fill="white" stroke="#1d4ed8" stroke-width="1.8"/>
    <!-- 3-term Fourier approximation S3(x) with Gibbs ripples -->
    <path d="M 65 105 C 78 178, 95 152, 118 164 C 142 152, 168 176, 195 162 L 225 48 C 252 34, 278 58, 302 46 C 325 58, 342 32, 355 105" fill="none" stroke="#b91c1c" stroke-width="1.8" stroke-dasharray="6,3"/>
    <text x="58" y="122" font-size="12" fill="currentColor">−π</text>
    <text x="352" y="122" font-size="12" fill="currentColor">π</text>
    <text x="195" y="54" font-size="12" fill="currentColor">1</text>
    <text x="188" y="164" font-size="12" fill="currentColor">−1</text>
    <text x="265" y="34" font-size="12" fill="#b91c1c">S₃(x) (Gibbs overshoot)</text>
    """,
)

GRAPH_DOC08_A = _svg_wrap(
    390,
    205,
    "1D Heat equation space-time domain [0, L] x [0, infinity) with Dirichlet BCs and IC",
    """
    <line x1="70" y1="165" x2="335" y2="165" stroke="currentColor" stroke-width="1.6"/>
    <line x1="90" y1="175" x2="90" y2="25" stroke="currentColor" stroke-width="1.6"/>
    <line x1="290" y1="165" x2="290" y2="30" stroke="#1d4ed8" stroke-width="2.2"/>
    <line x1="90" y1="165" x2="90" y2="30" stroke="#1d4ed8" stroke-width="2.2"/>
    <rect x="90" y="32" width="200" height="133" fill="#3b82f6" fill-opacity="0.08"/>
    <text x="342" y="169" font-size="13" font-style="italic" fill="currentColor">x</text>
    <text x="84" y="18" font-size="13" font-style="italic" fill="currentColor">t</text>
    <text x="86" y="182" font-size="12" fill="currentColor">0</text>
    <text x="286" y="182" font-size="12" fill="currentColor">L</text>
    <text x="132" y="102" font-size="13" font-weight="600" fill="currentColor">u_t = α² u_xx</text>
    <text x="8" y="96" font-size="12" fill="#1d4ed8">u(0, t) = 0</text>
    <text x="296" y="96" font-size="12" fill="#1d4ed8">u(L, t) = 0</text>
    <text x="135" y="186" font-size="12" fill="#b91c1c">IC: u(x, 0) = f(x)</text>
    """,
)

GRAPH_DOC08_B = _svg_wrap(
    410,
    200,
    "Temperature decay profiles u(x, t) at t = 0, t = t1, and t = t2",
    """
    <line x1="45" y1="172" x2="375" y2="172" stroke="currentColor" stroke-width="1.5"/>
    <line x1="60" y1="184" x2="60" y2="20" stroke="currentColor" stroke-width="1.5"/>
    <text x="380" y="176" font-size="13" font-style="italic" fill="currentColor">x</text>
    <text x="48" y="16" font-size="13" font-style="italic" fill="currentColor">u</text>
    <text x="56" y="190" font-size="12" fill="currentColor">0</text>
    <text x="336" y="190" font-size="12" fill="currentColor">L</text>
    <!-- t = 0 (tallest arch) -->
    <path d="M 60 172 Q 200 -5 340 172" fill="none" stroke="#b91c1c" stroke-width="2.4"/>
    <!-- t = t1 -->
    <path d="M 60 172 Q 200 65 340 172" fill="none" stroke="#1d4ed8" stroke-width="2.1" stroke-dasharray="6,3"/>
    <!-- t = t2 -->
    <path d="M 60 172 Q 200 125 340 172" fill="none" stroke="#047857" stroke-width="1.9" stroke-dasharray="3,3"/>
    <text x="215" y="45" font-size="12" fill="#b91c1c">t = 0</text>
    <text x="225" y="96" font-size="12" fill="#1d4ed8">t = t₁</text>
    <text x="235" y="142" font-size="12" fill="#047857">t = t₂ (→ 0)</text>
    """,
)

GRAPH_DOC09 = _svg_wrap(
    400,
    220,
    "Saddle point phase portrait with stable eigenvector v2 and unstable eigenvector v1",
    """
    <defs>
      <marker id="arr9u" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#b91c1c"/>
      </marker>
      <marker id="arr9s" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#047857"/>
      </marker>
    </defs>
    <line x1="30" y1="112" x2="365" y2="112" stroke="currentColor" stroke-width="1.2"/>
    <line x1="195" y1="205" x2="195" y2="18" stroke="currentColor" stroke-width="1.2"/>
    <text x="368" y="116" font-size="13" font-style="italic" fill="currentColor">x₁</text>
    <text x="201" y="24" font-size="13" font-style="italic" fill="currentColor">x₂</text>
    <!-- Unstable line y = x (outward arrows) -->
    <line x1="195" y1="112" x2="295" y2="30" stroke="#b91c1c" stroke-width="2.2" marker-end="url(#arr9u)"/>
    <line x1="195" y1="112" x2="95" y2="194" stroke="#b91c1c" stroke-width="2.2" marker-end="url(#arr9u)"/>
    <!-- Stable line y = -x (inward arrows) -->
    <line x1="105" y1="36" x2="188" y2="106" stroke="#047857" stroke-width="2.2" marker-end="url(#arr9s)"/>
    <line x1="285" y1="188" x2="202" y2="118" stroke="#047857" stroke-width="2.2" marker-end="url(#arr9s)"/>
    <!-- Hyperbolic trajectories -->
    <path d="M 140 30 Q 195 92 260 30" fill="none" stroke="#1d4ed8" stroke-width="1.6"/>
    <path d="M 130 194 Q 195 132 250 194" fill="none" stroke="#1d4ed8" stroke-width="1.6"/>
    <path d="M 85 65 Q 158 112 85 160" fill="none" stroke="#1d4ed8" stroke-width="1.6"/>
    <path d="M 305 65 Q 232 112 305 160" fill="none" stroke="#1d4ed8" stroke-width="1.6"/>
    <circle cx="195" cy="112" r="3.5" fill="currentColor"/>
    <text x="275" y="24" font-size="11" fill="#b91c1c">λ₁ = 2 (unstable)</text>
    <text x="28" y="34" font-size="11" fill="#047857">λ₂ = −1 (stable)</text>
    """,
)

GRAPH_DOC10_A = _svg_wrap(
    420,
    195,
    "Standing wave modes n = 1, n = 2, and n = 3 on a vibrating string [0, L]",
    """
    <line x1="45" y1="100" x2="375" y2="100" stroke="currentColor" stroke-width="1.4"/>
    <circle cx="60" cy="100" r="3.5" fill="currentColor"/>
    <circle cx="360" cy="100" r="3.5" fill="currentColor"/>
    <text x="55" y="122" font-size="12" fill="currentColor">0</text>
    <text x="356" y="122" font-size="12" fill="currentColor">L</text>
    <!-- Mode n=1 -->
    <path d="M 60 100 Q 210 15 360 100" fill="none" stroke="#1d4ed8" stroke-width="2.4"/>
    <!-- Mode n=2 -->
    <path d="M 60 100 Q 135 28 210 100 Q 285 172 360 100" fill="none" stroke="#b91c1c" stroke-width="2.0" stroke-dasharray="6,3"/>
    <!-- Mode n=3 -->
    <path d="M 60 100 Q 110 52 160 100 Q 210 148 260 100 Q 310 52 360 100" fill="none" stroke="#047857" stroke-width="1.8" stroke-dasharray="3,3"/>
    <text x="195" y="34" font-size="12" fill="#1d4ed8">n = 1</text>
    <text x="270" y="168" font-size="12" fill="#b91c1c">n = 2</text>
    <text x="288" y="66" font-size="12" fill="#047857">n = 3</text>
    """,
)

GRAPH_DOC10_B = _svg_wrap(
    390,
    205,
    "2D Laplace equation rectangle [0, a] x [0, b] with Dirichlet boundary conditions",
    """
    <rect x="95" y="45" width="200" height="115" fill="#3b82f6" fill-opacity="0.08" stroke="#1d4ed8" stroke-width="2.2"/>
    <line x1="95" y1="45" x2="295" y2="45" stroke="#b91c1c" stroke-width="3.0"/>
    <text x="150" y="108" font-size="14" font-weight="600" fill="currentColor">u_xx + u_yy = 0</text>
    <text x="145" y="35" font-size="12" font-weight="600" fill="#b91c1c">u(x, b) = f(x)</text>
    <text x="155" y="178" font-size="12" fill="#1d4ed8">u(x, 0) = 0</text>
    <text x="10" y="106" font-size="12" fill="#1d4ed8">u(0, y) = 0</text>
    <text x="303" y="106" font-size="12" fill="#1d4ed8">u(a, y) = 0</text>
    <text x="86" y="176" font-size="11" fill="currentColor">(0,0)</text>
    <text x="292" y="176" font-size="11" fill="currentColor">(a,0)</text>
    <text x="84" y="40" font-size="11" fill="currentColor">(0,b)</text>
    """,
)


DOCUMENTS: list[dict[str, Any]] = [
    {
        "id": "doc01",
        "split": "train",
        "topic": "Calculus I/II",
        "title": "Fundamental Theorem of Calculus & Substitution",
        "pages": 1,
        "graphs": 1,
        "focus": "Inline math in prose, definite integrals, u-substitution, boxed final answer, area graph",
        "body_html": f"""
<h2>1. Statement of the Fundamental Theorem of Calculus</h2>
<p>Suppose \\(f\\) is continuous on the closed interval \\([a, b]\\). Then:</p>
<ol>
  <li>The accumulation function \\(F(x) = \\int_a^x f(t)\\,dt\\) is differentiable on \\((a, b)\\) and satisfies \\(F'(x) = f(x)\\).</li>
  <li>If \\(G\\) is any antiderivative of \\(f\\) (so \\(G' = f\\)), then
    \\[\\int_a^b f(x)\\,dx = G(b) - G(a).\\]
  </li>
</ol>

<h2>2. Worked Example (Substitution Rule)</h2>
<p>Evaluate the definite integral \\(I = \\int_0^{{\\sqrt{{3}}}} x\\sqrt{{1 + x^2}}\\,dx\\).</p>
<p>Let \\(u = 1 + x^2\\), so \\(du = 2x\\,dx\\) and \\(x\\,dx = \\frac{{1}}{{2}}\\,du\\). Changing limits gives \\(u(0) = 1\\) and \\(u(\\sqrt{{3}}) = 4\\):</p>
\\[
  I = \\frac{{1}}{{2}} \\int_1^4 u^{{1/2}}\\,du
    = \\frac{{1}}{{2}} \\left[ \\frac{{2}}{{3}} u^{{3/2}} \\right]_1^4
    = \\frac{{1}}{{3}} \\bigl(4^{{3/2}} - 1^{{3/2}}\\bigr)
    = \\boxed{{\\frac{{7}}{{3}}}}.
\\]

<figure class="graph-box">
  {GRAPH_DOC01}
  <figcaption>Figure 1: Shaded area under \\(y = x\\sqrt{{1 + x^2}}\\) on \\([0, \\sqrt{{3}}]\\).</figcaption>
</figure>

<p class="note"><strong>Check:</strong> By the Mean Value Theorem for Integrals, the average value on \\([0, \\sqrt{{3}}]\\) is \\(f_{{\\text{{avg}}}} = \\frac{{7}}{{3\\sqrt{{3}}}} \\approx 1.35\\).</p>
""",
    },
    {
        "id": "doc02",
        "split": "train",
        "topic": "Calculus II/III",
        "title": "Taylor Series & Multivariable Gradient",
        "pages": 2,
        "graphs": 2,
        "focus": "Infinite sums, factorials, partial derivatives, gradient vector, contour graph",
        "body_html": f"""
<h2>1. Maclaurin Series of \\(\\sin x\\)</h2>
<p>The Taylor series of a smooth function \\(f\\) centered at \\(x = 0\\) is \\(\\sum_{{n=0}}^{{\\infty}} \\frac{{f^{{(n)}}(0)}}{{n!}} x^n\\). For \\(f(x) = \\sin x\\), all even derivatives vanish at \\(0\\), yielding:</p>
\\[
  \\sin x = \\sum_{{k=0}}^{{\\infty}} \\frac{{(-1)^k}}{{(2k+1)!}} x^{{2k+1}}
          = x - \\frac{{x^3}}{{3!}} + \\frac{{x^5}}{{5!}} - \\cdots, \\qquad R = \\infty.
\\]
<p>By Taylor's remainder bound on \\([-1, 1]\\), the cubic approximation \\(T_3(x) = x - \\frac{{x^3}}{{6}}\\) satisfies \\(|\\sin x - T_3(x)| \\le \\frac{{|x|^5}}{{120}} < 0.0084\\).</p>

<figure class="graph-box">
  {GRAPH_DOC02_A}
  <figcaption>Figure 1: \\(\\sin x\\) compared with \\(T_1(x) = x\\) and \\(T_3(x) = x - x^3/6\\).</figcaption>
</figure>

<div class="page-break"></div>

<h2>2. Partial Derivatives, Gradient &amp; Chain Rule</h2>
<p>Consider the elliptic paraboloid \\(f(x, y) = x^2 + 4y^2\\). Its partial derivatives and gradient vector are:</p>
\\[
  \\frac{{\\partial f}}{{\\partial x}} = 2x, \\qquad
  \\frac{{\\partial f}}{{\\partial y}} = 8y, \\qquad
  \\nabla f(x, y) = \\langle 2x,\\, 8y \\rangle.
\\]
<p>At the point \\(P = (2, 1)\\), we have \\(f(2,1) = 8\\) and \\(\\nabla f(2,1) = \\langle 4, 8 \\rangle\\). The directional derivative along the unit vector \\(\\mathbf{{u}} = \\langle \\frac{{3}}{{5}}, \\frac{{4}}{{5}} \\rangle\\) is:</p>
\\[
  D_{{\\mathbf{{u}}}} f(2, 1) = \\nabla f(2, 1) \\cdot \\mathbf{{u}} = 4\\left(\\frac{{3}}{{5}}\\right) + 8\\left(\\frac{{4}}{{5}}\\right) = \\boxed{{\\frac{{44}}{{5}}}}.
\\]
<p>Along a curve \\(\\mathbf{{r}}(t) = \\langle x(t), y(t) \\rangle\\), the multivariable chain rule gives \\(\\frac{{d}}{{dt}} f(\\mathbf{{r}}(t)) = \\nabla f(\\mathbf{{r}}(t)) \\cdot \\mathbf{{r}}'(t)\\), which vanishes along any level curve \\(f(x,y) = c\\).</p>

<figure class="graph-box">
  {GRAPH_DOC02_B}
  <figcaption>Figure 2: Elliptical level curves \\(x^2 + 4y^2 = c\\) with orthogonal gradient \\(\\nabla f(2,1)\\).</figcaption>
</figure>
""",
    },
    {
        "id": "doc03",
        "split": "train",
        "topic": "Linear Algebra",
        "title": "Gaussian Elimination, Rank & Null Space",
        "pages": 2,
        "graphs": 1,
        "focus": "3x4 augmented matrices, row operation arrows, parametric vector solutions, Rank-Nullity",
        "body_html": f"""
<h2>1. Row Reduction of an Augmented System</h2>
<p>Solve the linear system \\(A\\mathbf{{x}} = \\mathbf{{b}}\\) using elementary row operations:</p>
\\[
  \\left[\\begin{{array}}{{cccc|c}}
    1 & 2 & -1 & 3 & 4 \\\\
    2 & 4 & -1 & 7 & 9 \\\\
    -1 & -2 & 2 & -2 & -3
  \\end{{array}}\\right]
  \\xrightarrow{{\\substack{{R_2 \\leftarrow R_2 - 2R_1 \\\\ R_3 \\leftarrow R_3 + R_1}}}}
  \\left[\\begin{{array}}{{cccc|c}}
    1 & 2 & -1 & 3 & 4 \\\\
    0 & 0 & 1 & 1 & 1 \\\\
    0 & 0 & 1 & 1 & 1
  \\end{{array}}\\right]
  \\xrightarrow{{\\substack{{R_3 \\leftarrow R_3 - R_2 \\\\ R_1 \\leftarrow R_1 + R_2}}}}
  \\left[\\begin{{array}}{{cccc|c}}
    1 & 2 & 0 & 4 & 5 \\\\
    0 & 0 & 1 & 1 & 1 \\\\
    0 & 0 & 0 & 0 & 0
  \\end{{array}}\\right].
\\]

<h2>2. Parametric Vector Form &amp; Rank-Nullity</h2>
<p>The pivot variables are \\(x_1, x_3\\) and the free variables are \\(x_2 = s\\), \\(x_4 = t\\) with \\(s, t \\in \\mathbb{{R}}\\). Thus:</p>
\\[
  \\mathbf{{x}} =
  \\begin{{bmatrix}} 5 \\\\ 0 \\\\ 1 \\\\ 0 \\end{{bmatrix}}
  + s \\begin{{bmatrix}} -2 \\\\ 1 \\\\ 0 \\\\ 0 \\end{{bmatrix}}
  + t \\begin{{bmatrix}} -4 \\\\ 0 \\\\ -1 \\\\ 1 \\end{{bmatrix}}.
\\]
<ul>
  <li><strong>Rank:</strong> \\(\\operatorname{{rank}}(A) = 2\\) (two pivots, columns 1 and 3 form a basis for \\(\\operatorname{{Col}}(A)\\)).</li>
  <li><strong>Nullity:</strong> \\(\\dim \\operatorname{{Nul}}(A) = 2\\), spanned by \\((-2, 1, 0, 0)^T\\) and \\((-4, 0, -1, 1)^T\\).</li>
  <li><strong>Rank-Nullity Check:</strong> \\(\\operatorname{{rank}}(A) + \\operatorname{{nullity}}(A) = 2 + 2 = 4 = n\\).</li>
</ul>

<div class="page-break"></div>

<h2>3. Orthogonality of Fundamental Subspaces (2D Illustration)</h2>
<p>For the rank-1 matrix \\(B = \\begin{{bmatrix}} 2 & 1 \\\\ 4 & 2 \\end{{bmatrix}}\\), every vector \\(\\mathbf{{n}} \\in \\operatorname{{Nul}}(B)\\) satisfies \\(2n_1 + n_2 = 0\\), so \\(\\operatorname{{Row}}(B) \\perp \\operatorname{{Nul}}(B)\\).</p>

<figure class="graph-box">
  {GRAPH_DOC03}
  <figcaption>Figure 1: Orthogonal complement geometry \\(\\operatorname{{Row}}(B) \\perp \\operatorname{{Nul}}(B)\\) in \\(\\mathbb{{R}}^2\\).</figcaption>
</figure>
""",
    },
    {
        "id": "doc04",
        "split": "train",
        "topic": "Linear Algebra",
        "title": "Eigenvalues, Eigenvectors & Diagonalization",
        "pages": 2,
        "graphs": 1,
        "focus": "Determinants, Greek lambda, 2x2 matrices, P D P^-1, structured summary table",
        "body_html": f"""
<h2>1. Characteristic Polynomial &amp; Eigenpairs</h2>
<p>Find the eigenvalues and eigenvectors of the symmetric matrix \\(A = \\begin{{bmatrix}} 2 & 1 \\\\ 1 & 2 \\end{{bmatrix}}\\).</p>
\\[
  p(\\lambda) = \\det(A - \\lambda I)
  = \\begin{{vmatrix}} 2 - \\lambda & 1 \\\\ 1 & 2 - \\lambda \\end{{vmatrix}}
  = (2 - \\lambda)^2 - 1
  = \\lambda^2 - 4\\lambda + 3
  = (\\lambda - 3)(\\lambda - 1) = 0.
\\]
<p>Hence \\(\\lambda_1 = 3\\) and \\(\\lambda_2 = 1\\). Solving \\((A - \\lambda_i I)\\mathbf{{v}}_i = \\mathbf{{0}}\\):</p>
<ul>
  <li>For \\(\\lambda_1 = 3\\): \\(\\begin{{bmatrix}} -1 & 1 \\\\ 1 & -1 \\end{{bmatrix}} \\mathbf{{v}}_1 = \\mathbf{{0}} \\implies \\mathbf{{v}}_1 = \\begin{{bmatrix}} 1 \\\\ 1 \\end{{bmatrix}}\\).</li>
  <li>For \\(\\lambda_2 = 1\\): \\(\\begin{{bmatrix}} 1 & 1 \\\\ 1 & 1 \\end{{bmatrix}} \\mathbf{{v}}_2 = \\mathbf{{0}} \\implies \\mathbf{{v}}_2 = \\begin{{bmatrix}} -1 \\\\ 1 \\end{{bmatrix}}\\).</li>
</ul>

<table>
  <caption>Table 1: Spectral summary for \\(A\\)</caption>
  <thead>
    <tr><th>Eigenvalue \\(\\lambda_i\\)</th><th>Eigenvector \\(\\mathbf{{v}}_i\\)</th><th>Algebraic Mult.</th><th>Geometric Effect</th></tr>
  </thead>
  <tbody>
    <tr><td>\\(\\lambda_1 = 3\\)</td><td>\\((1, 1)^T\\)</td><td>1</td><td>Stretch by factor 3</td></tr>
    <tr><td>\\(\\lambda_2 = 1\\)</td><td>\\((-1, 1)^T\\)</td><td>1</td><td>Invariant line (fixed)</td></tr>
  </tbody>
</table>

<div class="page-break"></div>

<h2>2. Diagonalization &amp; Matrix Powers</h2>
<p>Setting \\(P = \\begin{{bmatrix}} 1 & -1 \\\\ 1 & 1 \\end{{bmatrix}}\\) and \\(D = \\begin{{bmatrix}} 3 & 0 \\\\ 0 & 1 \\end{{bmatrix}}\\), we have \\(P^{{-1}} = \\frac{{1}}{{2}} \\begin{{bmatrix}} 1 & 1 \\\\ -1 & 1 \\end{{bmatrix}}\\) and \\(A = PDP^{{-1}}\\). Therefore, for any integer \\(k \\ge 1\\):</p>
\\[
  A^k = P D^k P^{{-1}} = \\frac{{1}}{{2}} \\begin{{bmatrix}} 3^k + 1 & 3^k - 1 \\\\ 3^k - 1 & 3^k + 1 \\end{{bmatrix}}.
\\]

<figure class="graph-box">
  {GRAPH_DOC04}
  <figcaption>Figure 1: Geometric action of \\(A\\) along its orthogonal eigenbasis \\(\\mathbf{{v}}_1, \\mathbf{{v}}_2\\).</figcaption>
</figure>
""",
    },
    {
        "id": "doc05",
        "split": "train",
        "topic": "ODE",
        "title": "First-Order Linear & Logistic ODEs",
        "pages": 1,
        "graphs": 1,
        "focus": "Integrating factor, initial value problem, separable logistic ODE, S-curve graph",
        "body_html": f"""
<h2>1. Integrating Factor Method</h2>
<p>Solve the initial value problem \\(y' + 2xy = 4x\\), with \\(y(0) = 5\\).</p>
<p>The integrating factor is \\(\\mu(x) = \\exp\\bigl(\\int 2x\\,dx\\bigr) = e^{{x^2}}\\). Multiplying through gives:</p>
\\[
  \\frac{{d}}{{dx}}\\bigl(e^{{x^2}} y\\bigr) = 4x e^{{x^2}}
  \\implies e^{{x^2}} y = 2e^{{x^2}} + C
  \\implies y(x) = 2 + C e^{{-x^2}}.
\\]
<p>Applying \\(y(0) = 5\\) yields \\(C = 3\\), so \\(\\boxed{{y(x) = 2 + 3e^{{-x^2}}}}\\).</p>

<h2>2. Separable Logistic Equation</h2>
<p>The logistic model \\(\\frac{{dy}}{{dt}} = r y\\left(1 - \\frac{{y}}{{K}}\\right)\\) with \\(r, K > 0\\) separates via partial fractions:</p>
\\[
  \\left(\\frac{{1}}{{y}} + \\frac{{1}}{{K - y}}\\right) dy = r\\,dt
  \\implies y(t) = \\frac{{K}}{{1 + A e^{{-rt}}}}, \\qquad A = \\frac{{K - y_0}}{{y_0}}.
\\]
<p>Equilibria are \\(y = 0\\) (unstable) and \\(y = K\\) (asymptotically stable); the growth rate peaks at \\(y = K/2\\).</p>

<figure class="graph-box">
  {GRAPH_DOC05}
  <figcaption>Figure 1: Logistic trajectories approaching carrying capacity \\(K\\) from below and above.</figcaption>
</figure>
""",
    },
    {
        "id": "doc06",
        "split": "train",
        "topic": "ODE",
        "title": "Second-Order Damped Oscillators & Phase Portrait",
        "pages": 2,
        "graphs": 2,
        "focus": "Characteristic equation, piecewise/cases classification, Greek alpha/omega, 2 graphs",
        "body_html": f"""
<h2>1. Homogeneous Damped Oscillator</h2>
<p>Consider a mass-spring-damper system \\(m y'' + c y' + k y = 0\\) with \\(m, c, k > 0\\). Substituting \\(y = e^{{rt}}\\) gives \\(mr^2 + cr + k = 0\\) with discriminant \\(\\Delta = c^2 - 4mk\\):</p>
\\[
  y(t) = \\begin{{cases}}
    c_1 e^{{r_1 t}} + c_2 e^{{r_2 t}}, & \\Delta > 0 \\text{{ (overdamped),}} \\\\
    (c_1 + c_2 t) e^{{rt}}, & \\Delta = 0 \\text{{ (critically damped),}} \\\\
    e^{{-\\alpha t}}\\bigl(c_1 \\cos(\\omega t) + c_2 \\sin(\\omega t)\\bigr), & \\Delta < 0 \\text{{ (underdamped).}}
  \\end{{cases}}
\\]
<p>Here \\(\\alpha = \\frac{{c}}{{2m}}\\) is the decay rate and \\(\\omega = \\frac{{\\sqrt{{4mk - c^2}}}}{{2m}}\\) is the quasi-frequency.</p>

<h2>2. Worked IVP</h2>
<p>Solve \\(y'' + 2y' + 5y = 0\\), \\(y(0) = 1\\), \\(y'(0) = -1\\). The roots are \\(r = -1 \\pm 2i\\), so \\(y(t) = e^{{-t}}(c_1 \\cos 2t + c_2 \\sin 2t)\\). From \\(y(0) = 1\\) we get \\(c_1 = 1\\), and \\(y'(0) = -c_1 + 2c_2 = -1 \\implies c_2 = 0\\):</p>
\\[
  \\boxed{{y(t) = e^{{-t}} \\cos(2t).}}
\\]

<figure class="graph-box">
  {GRAPH_DOC06_A}
  <figcaption>Figure 1: Underdamped response \\(y(t) = e^{{-t}}\\cos(2t)\\) bounded by \\(\\pm e^{{-t}}\\).</figcaption>
</figure>

<div class="page-break"></div>

<h2>3. Phase-Plane Representation</h2>
<p>Setting \\(v = y'\\) turns the ODE into the first-order system \\(y' = v\\), \\(v' = -5y - 2v\\). Because \\(\\operatorname{{Re}}(r) = -1 < 0\\), every trajectory spirals inward toward the equilibrium \\((0, 0)\\).</p>

<figure class="graph-box">
  {GRAPH_DOC06_B}
  <figcaption>Figure 2: Spiral sink in the \\((y, y')\\) phase plane.</figcaption>
</figure>
""",
    },
    {
        "id": "doc07",
        "split": "train",
        "topic": "PDE",
        "title": "Fourier Series & Gibbs Phenomenon",
        "pages": 2,
        "graphs": 1,
        "focus": "Piecewise function, trigonometric orthogonality, Fourier integrals, odd-index sum, square wave graph",
        "body_html": f"""
<h2>1. Fourier Series on \\([-\\pi, \\pi]\\)</h2>
<p>For a \\(2\\pi\\)-periodic piecewise smooth function \\(f\\), its Fourier series is:</p>
\\[
  f(x) \\sim \\frac{{a_0}}{{2}} + \\sum_{{n=1}}^{{\\infty}} \\bigl(a_n \\cos(nx) + b_n \\sin(nx)\\bigr),
\\]
<p>with Euler-Fourier coefficients:</p>
\\[
  a_n = \\frac{{1}}{{\\pi}} \\int_{{-\\pi}}^{{\\pi}} f(x)\\cos(nx)\\,dx, \\qquad
  b_n = \\frac{{1}}{{\\pi}} \\int_{{-\\pi}}^{{\\pi}} f(x)\\sin(nx)\\,dx.
\\]

<h2>2. Square Wave Expansion</h2>
<p>Let \\(f(x)\\) be the odd square wave defined on \\((-\\pi, \\pi)\\) by:</p>
\\[
  f(x) = \\begin{{cases}}
    -1, & -\\pi < x < 0, \\\\
    +1, & 0 < x < \\pi.
  \\end{{cases}}
\\]
<p>Since \\(f\\) is odd, \\(a_n = 0\\) for all \\(n \\ge 0\\), and:</p>
\\[
  b_n = \\frac{{2}}{{\\pi}} \\int_0^{{\\pi}} \\sin(nx)\\,dx
      = \\frac{{2}}{{n\\pi}} \\bigl(1 - (-1)^n\\bigr)
      = \\begin{{cases}}
          \\dfrac{{4}}{{n\\pi}}, & n \\text{{ odd,}} \\\\[6pt]
          0, & n \\text{{ even.}}
        \\end{{cases}}
\\]

<div class="page-break"></div>

<p>Therefore the Fourier sine series and Parseval's identity give:</p>
\\[
  f(x) \\sim \\frac{{4}}{{\\pi}} \\sum_{{k=0}}^{{\\infty}} \\frac{{\\sin\\bigl((2k+1)x\\bigr)}}{{2k+1}}, \\qquad
  \\sum_{{k=0}}^{{\\infty}} \\frac{{1}}{{(2k+1)^2}} = \\frac{{\\pi^2}}{{8}}.
\\]
<p>At jump discontinuities \\(x = 0, \\pm\\pi\\), the series converges to the midpoint \\(0\\), while partial sums \\(S_N(x)\\) exhibit a persistent \\(\\approx 9\\%\\) Gibbs overshoot.</p>

<figure class="graph-box">
  {GRAPH_DOC07}
  <figcaption>Figure 1: Odd square wave \\(f(x)\\) and 3-term partial sum \\(S_3(x)\\).</figcaption>
</figure>
""",
    },
    {
        "id": "doc08",
        "split": "train",
        "topic": "PDE",
        "title": "1D Heat Equation via Separation of Variables",
        "pages": 2,
        "graphs": 2,
        "focus": "Partial derivatives u_t = alpha^2 u_xx, separation constant, BVP eigenvalues, 2 PDE diagrams",
        "body_html": f"""
<h2>1. Initial-Boundary Value Problem</h2>
<p>Consider heat conduction in an insulated rod of length \\(L\\) with fixed zero-temperature ends:</p>
\\[
  \\frac{{\\partial u}}{{\\partial t}} = \\alpha^2 \\frac{{\\partial^2 u}}{{\\partial x^2}}, \\quad 0 < x < L,\\; t > 0,
\\]
\\[
  u(0, t) = 0, \\qquad u(L, t) = 0, \\qquad u(x, 0) = f(x).
\\]

<figure class="graph-box">
  {GRAPH_DOC08_A}
  <figcaption>Figure 1: Space-time domain \\([0, L] \\times [0, \\infty)\\) with boundary and initial conditions.</figcaption>
</figure>

<h2>2. Separation of Variables</h2>
<p>Assume a product solution \\(u(x, t) = X(x)T(t)\\). Dividing the PDE by \\(\\alpha^2 X(x)T(t)\\) yields:</p>
\\[
  \\frac{{T'(t)}}{{\\alpha^2 T(t)}} = \\frac{{X''(x)}}{{X(x)}} = -\\lambda.
\\]
<p>Only \\(\\lambda > 0\\) yields nontrivial solutions satisfying \\(X(0) = X(L) = 0\\):</p>
\\[
  \\lambda_n = \\left(\\frac{{n\\pi}}{{L}}\\right)^2, \\qquad
  X_n(x) = \\sin\\left(\\frac{{n\\pi x}}{{L}}\\right), \\qquad
  T_n(t) = e^{{-\\alpha^2 (n\\pi/L)^2 t}}, \\quad n = 1, 2, 3, \\dots
\\]

<div class="page-break"></div>

<h2>3. Superposition &amp; Decay Behavior</h2>
<p>By linearity, the full solution is the Fourier sine expansion:</p>
\\[
  \\boxed{{u(x, t) = \\sum_{{n=1}}^{{\\infty}} B_n \\sin\\left(\\frac{{n\\pi x}}{{L}}\\right) e^{{-\\alpha^2 (n\\pi/L)^2 t}},}}
  \\qquad B_n = \\frac{{2}}{{L}} \\int_0^L f(x) \\sin\\left(\\frac{{n\\pi x}}{{L}}\\right) dx.
\\]
<p>Higher modes decay rapidly (proportional to \\(n^2\\)), smoothing any initial corners instantly for \\(t > 0\\).</p>

<figure class="graph-box">
  {GRAPH_DOC08_B}
  <figcaption>Figure 2: Temperature profiles \\(u(x, t)\\) decaying toward steady state \\(u \\equiv 0\\).</figcaption>
</figure>
""",
    },
    {
        "id": "doc09",
        "split": "holdout",
        "topic": "ODE + Linear Algebra",
        "title": "Linear Systems of ODEs & Saddle Phase Portrait",
        "pages": 2,
        "graphs": 1,
        "focus": "HOLDOUT TEST: vector ODE x' = Ax, eigenvectors, Wronskian, IVP, saddle phase portrait",
        "body_html": f"""
<h2>1. First-Order Linear System</h2>
<p>Solve the planar linear initial value problem \\(\\mathbf{{x}}'(t) = A\\mathbf{{x}}(t)\\) with:</p>
\\[
  A = \\begin{{bmatrix}} 1/2 & 3/2 \\\\ 3/2 & 1/2 \\end{{bmatrix}}, \\qquad
  \\mathbf{{x}}(0) = \\begin{{bmatrix}} 3 \\\\ 1 \\end{{bmatrix}}.
\\]
<p>First compute the trace and determinant: \\(\\operatorname{{tr}}(A) = 1\\) and \\(\\det(A) = \\frac{{1}}{{4}} - \\frac{{9}}{{4}} = -2 < 0\\). Thus the origin is a <strong>saddle point</strong>:</p>
\\[
  \\lambda^2 - \\lambda - 2 = (\\lambda - 2)(\\lambda + 1) = 0 \\implies \\lambda_1 = 2,\\; \\lambda_2 = -1.
\\]

<h2>2. Eigenvectors, General Solution &amp; IVP</h2>
<ul>
  <li>For \\(\\lambda_1 = 2\\): \\(\\mathbf{{v}}_1 = \\begin{{bmatrix}} 1 \\\\ 1 \\end{{bmatrix}}\\) (unstable manifold, grows like \\(e^{{2t}}\\)).</li>
  <li>For \\(\\lambda_2 = -1\\): \\(\\mathbf{{v}}_2 = \\begin{{bmatrix}} 1 \\\\ -1 \\end{{bmatrix}}\\) (stable manifold, decays like \\(e^{{-t}}\\)).</li>
</ul>
<p>The general solution has Wronskian \\(W(t) = \\det[e^{{2t}}\\mathbf{{v}}_1,\\; e^{{-t}}\\mathbf{{v}}_2] = -2e^t \\ne 0\\):</p>
\\[
  \\mathbf{{x}}(t) = c_1 e^{{2t}} \\begin{{bmatrix}} 1 \\\\ 1 \\end{{bmatrix}} + c_2 e^{{-t}} \\begin{{bmatrix}} 1 \\\\ -1 \\end{{bmatrix}}.
\\]
<p>Imposing \\(\\mathbf{{x}}(0) = (3, 1)^T\\) gives \\(c_1 + c_2 = 3\\) and \\(c_1 - c_2 = 1\\), so \\(c_1 = 2, c_2 = 1\\):</p>
\\[
  \\boxed{{\\mathbf{{x}}(t) = \\begin{{bmatrix}} 2e^{{2t}} + e^{{-t}} \\\\ 2e^{{2t}} - e^{{-t}} \\end{{bmatrix}}.}}
\\]

<div class="page-break"></div>

<h2>3. Phase Portrait</h2>
<p>All trajectories except those on the stable line \\(x_2 = -x_1\\) bend asymptotically toward the unstable line \\(x_2 = x_1\\) as \\(t \\to \\infty\\).</p>

<figure class="graph-box">
  {GRAPH_DOC09}
  <figcaption>Figure 1: Saddle-point phase portrait with stable (\\(\\lambda_2 = -1\\)) and unstable (\\(\\lambda_1 = 2\\)) manifolds.</figcaption>
</figure>
""",
    },
    {
        "id": "doc10",
        "split": "holdout",
        "topic": "PDE",
        "title": "1D Wave Equation & 2D Laplace's Equation",
        "pages": 2,
        "graphs": 2,
        "focus": "HOLDOUT TEST: wave modes, d'Alembert, 2D Laplace sinh/sin series, BC table, 2 diagrams",
        "body_html": f"""
<h2>1. 1D Wave Equation (Plucked String)</h2>
<p>A taut string of length \\(L\\) with fixed endpoints obeys \\(u_{{tt}} = c^2 u_{{xx}}\\) for \\(0 < x < L\\), \\(t > 0\\), with \\(u(0,t) = u(L,t) = 0\\), \\(u(x,0) = f(x)\\), and \\(u_t(x,0) = g(x)\\). Separation of variables gives standing-wave normal modes:</p>
\\[
  u(x, t) = \\sum_{{n=1}}^{{\\infty}} \\sin\\left(\\frac{{n\\pi x}}{{L}}\\right)
  \\left[ A_n \\cos\\left(\\frac{{n\\pi c t}}{{L}}\\right) + B_n \\sin\\left(\\frac{{n\\pi c t}}{{L}}\\right) \\right].
\\]
<p>On the infinite line \\(-\\infty < x < \\infty\\), d'Alembert's formula expresses the solution as left- and right-traveling waves:</p>
\\[
  u(x, t) = \\frac{{1}}{{2}}\\bigl[f(x - ct) + f(x + ct)\\bigr] + \\frac{{1}}{{2c}} \\int_{{x - ct}}^{{x + ct}} g(\\xi)\\,d\\xi.
\\]

<figure class="graph-box">
  {GRAPH_DOC10_A}
  <figcaption>Figure 1: First three standing-wave normal modes (\\(n = 1, 2, 3\\)) on \\([0, L]\\).</figcaption>
</figure>

<div class="page-break"></div>

<h2>2. 2D Laplace's Equation on a Rectangle</h2>
<p>Steady-state temperature \\(u(x, y)\\) on \\([0, a] \\times [0, b]\\) satisfies \\(\\nabla^2 u = u_{{xx}} + u_{{yy}} = 0\\) with Dirichlet boundary conditions:</p>

<table>
  <caption>Table 1: Boundary conditions on \\([0, a] \\times [0, b]\\)</caption>
  <thead>
    <tr><th>Edge</th><th>Condition</th><th>Role in Separation \\(X(x)Y(y)\\)</th></tr>
  </thead>
  <tbody>
    <tr><td>Left / Right</td><td>\\(u(0,y) = u(a,y) = 0\\)</td><td>Fixes \\(X_n(x) = \\sin(n\\pi x / a)\\)</td></tr>
    <tr><td>Bottom</td><td>\\(u(x,0) = 0\\)</td><td>Selects \\(Y_n(y) = \\sinh(n\\pi y / a)\\)</td></tr>
    <tr><td>Top</td><td>\\(u(x,b) = f(x)\\)</td><td>Determines Fourier coefficients \\(C_n\\)</td></tr>
  </tbody>
</table>

\\[
  \\boxed{{u(x, y) = \\sum_{{n=1}}^{{\\infty}} C_n \\sin\\left(\\frac{{n\\pi x}}{{a}}\\right) \\frac{{\\sinh(n\\pi y / a)}}{{\\sinh(n\\pi b / a)}},}}
  \\qquad C_n = \\frac{{2}}{{a}} \\int_0^a f(x) \\sin\\left(\\frac{{n\\pi x}}{{a}}\\right) dx.
\\]

<figure class="graph-box">
  {GRAPH_DOC10_B}
  <figcaption>Figure 2: Rectangular Dirichlet domain for Laplace's equation \\(u_{{xx}} + u_{{yy}} = 0\\).</figcaption>
</figure>
""",
    },
]


DOC_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{doc_id}: {title} — Docling v2 Handwriting Corpus</title>
  <script>
    window.MathJax = {{
      tex: {{
        inlineMath: [['\\\\(', '\\\\)']],
        displayMath: [['\\\\[', '\\\\]']]
      }}
    }};
  </script>
  <script defer src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-mml-chtml.js"></script>
  <style>
    :root {{
      color-scheme: light;
      --fg: #111827;
      --muted: #4b5563;
      --border: #d1d5db;
      --accent: #1d4ed8;
      --surface: #f9fafb;
    }}
    body {{
      margin: 0;
      padding: 1.5rem 1.25rem 3rem;
      background: #f3f4f6;
      color: var(--fg);
      font: 15px/1.65 "Georgia", "Times New Roman", serif;
    }}
    .sheet {{
      max-width: 780px;
      margin: 0 auto;
      background: #ffffff;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 2rem 2.4rem 2.6rem;
      box-shadow: 0 2px 12px rgb(0 0 0 / 0.06);
    }}
    .sheet-nav {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 1rem;
      font: 13px/1.4 system-ui, -apple-system, sans-serif;
    }}
    .sheet-nav a {{
      color: var(--accent);
      text-decoration: none;
      font-weight: 600;
    }}
    .badge {{
      display: inline-block;
      padding: 0.15rem 0.55rem;
      border-radius: 999px;
      font: 600 12px/1.3 system-ui, sans-serif;
      border: 1px solid var(--border);
      background: var(--surface);
    }}
    .badge-holdout {{
      border-color: #b45309;
      background: #fef3c7;
      color: #92400e;
    }}
    .badge-train {{
      border-color: #1d4ed8;
      background: #eff6ff;
      color: #1e40af;
    }}
    header.doc-head {{
      border-bottom: 2px solid var(--fg);
      padding-bottom: 0.65rem;
      margin-bottom: 1.4rem;
    }}
    header.doc-head h1 {{
      margin: 0.35rem 0 0.2rem;
      font-size: 1.55rem;
      line-height: 1.25;
      font-family: system-ui, -apple-system, sans-serif;
    }}
    .meta-line {{
      margin: 0;
      font: 13px/1.4 system-ui, -apple-system, sans-serif;
      color: var(--muted);
    }}
    h2 {{
      margin: 1.35rem 0 0.45rem;
      font: 700 1.08rem/1.3 system-ui, -apple-system, sans-serif;
      color: #111827;
    }}
    p, li {{ margin: 0.5rem 0; }}
    .graph-box {{
      margin: 1.25rem auto;
      padding: 0.85rem 1rem 0.65rem;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: #fcfcfd;
      text-align: center;
    }}
    .math-graph {{
      max-width: 100%;
      height: auto;
      display: block;
      margin: 0 auto;
      color: #111827;
    }}
    figcaption {{
      margin-top: 0.45rem;
      font: 13px/1.4 system-ui, -apple-system, sans-serif;
      color: var(--muted);
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 1rem 0;
      font: 13.5px/1.45 system-ui, -apple-system, sans-serif;
    }}
    caption {{
      text-align: left;
      font-weight: 600;
      margin-bottom: 0.35rem;
      color: var(--muted);
    }}
    th, td {{
      border: 1px solid var(--border);
      padding: 0.45rem 0.65rem;
      text-align: left;
    }}
    th {{ background: var(--surface); }}
    .note {{
      padding: 0.6rem 0.85rem;
      border-left: 3px solid var(--accent);
      background: #f8fafc;
      font-size: 0.94rem;
    }}
    .page-break {{
      margin: 1.6rem 0;
      border-top: 1px dashed #cbd5e1;
      position: relative;
    }}
    .page-break::after {{
      content: "Suggested Page 2";
      position: absolute;
      top: -0.65rem;
      right: 0;
      background: #fff;
      padding: 0 0.4rem;
      font: 11px system-ui, sans-serif;
      color: #6b7280;
    }}
    @media print {{
      body {{ background: #fff; padding: 0; }}
      .sheet {{ border: 0; box-shadow: none; padding: 0.4in; max-width: none; }}
      .sheet-nav {{ display: none; }}
      .page-break {{ border: 0; page-break-before: always; break-before: page; margin: 0; }}
      .page-break::after {{ display: none; }}
    }}
  </style>
</head>
<body>
  <div class="sheet">
    <nav class="sheet-nav" aria-label="Corpus navigation">
      <a href="/corpus">← All 10 Corpus Documents</a>
      <div>
        <button type="button" onclick="window.print()" style="cursor:pointer;padding:4px 10px;border-radius:6px;border:1px solid #cbd5e1;background:#f8fafc;font:600 12px system-ui;">Print / Save PDF</button>
      </div>
    </nav>
    <header class="doc-head">
      <span class="badge badge-{split}">{doc_id} · {split_label}</span>
      <span class="badge">{topic}</span>
      <span class="badge">{pages} page(s) · {graphs} graph(s)</span>
      <h1>{title}</h1>
      <p class="meta-line">Handwriting stress test: {focus}</p>
    </header>
    <main>
      {body_html}
    </main>
  </div>
</body>
</html>
"""


INDEX_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Handwriting Calibration Corpus (10 Docs) — Docling v2 Studio</title>
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #f6f7fb;
      --surface: #ffffff;
      --fg: #141821;
      --muted: #4b5565;
      --border: #d1d5db;
      --accent: #1d4ed8;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #0f1218;
        --surface: #171b24;
        --fg: #eef2f8;
        --muted: #a6b0c3;
        --border: #334155;
        --accent: #60a5fa;
      }}
    }}
    body {{
      margin: 0;
      padding: 1.75rem 1.25rem 3.5rem;
      background: var(--bg);
      color: var(--fg);
      font: 15px/1.55 system-ui, -apple-system, sans-serif;
    }}
    main {{ max-width: 960px; margin: 0 auto; }}
    .top {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 0.75rem; margin-bottom: 1rem; }}
    h1 {{ margin: 0; font-size: 1.5rem; }}
    a {{ color: var(--accent); }}
    .lead {{ color: var(--muted); margin: 0.35rem 0 1.4rem; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 0.9rem; }}
    .card {{
      display: flex;
      flex-direction: column;
      gap: 0.4rem;
      padding: 1rem 1.1rem;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      text-decoration: none;
      color: inherit;
    }}
    .card:hover {{ border-color: var(--accent); }}
    .card-top {{ display: flex; justify-content: space-between; gap: 0.5rem; font-size: 12px; font-weight: 700; }}
    .tag-train {{ color: #1d4ed8; }}
    .tag-holdout {{ color: #b45309; }}
    .card h2 {{ margin: 0.1rem 0 0; font-size: 1rem; line-height: 1.3; }}
    .card p {{ margin: 0; font-size: 0.84rem; color: var(--muted); }}
    .card-meta {{ font-size: 0.78rem; color: var(--muted); margin-top: auto; padding-top: 0.4rem; }}
    .tips {{
      margin-top: 1.8rem;
      padding: 1rem 1.2rem;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      font-size: 0.88rem;
    }}
    .tips h2 {{ margin: 0 0 0.5rem; font-size: 1rem; }}
    .tips ul {{ margin: 0; padding-left: 1.25rem; }}
  </style>
</head>
<body>
  <main>
    <div class="top">
      <h1>Docling v2 Handwriting Calibration Corpus (10 Documents)</h1>
      <a href="/">← Open Docling v2 Studio</a>
    </div>
    <p class="lead">
      Copy these 10 reference sheets by hand (including the graphs), scan or export them as PDFs/images,
      convert them in Docling v2 Studio, and save your edited ground truth in the <strong>Ground Truth Editor</strong> tab.
      <strong>8 documents</strong> are designated for training and <strong>2 documents (doc09–doc10)</strong> are held out strictly for unbiased evaluation.
    </p>
    <div class="grid">
      {cards}
    </div>
    <section class="tips">
      <h2>Handwriting &amp; Scanning Tips</h2>
      <ul>
        <li>Write naturally in your real lecture-note style (your usual ink color, spacing, arrows, boxes, and shorthand).</li>
        <li>Keep <strong>doc09</strong> and <strong>doc10</strong> completely untouched during training so we can measure true before-vs-after improvement on unseen handwriting.</li>
        <li>In Docling v2 Studio, convert each scan, switch to the <strong>Ground Truth Editor</strong> tab, pick its Corpus ID (e.g. <code>doc01</code>), fix any errors, and click <strong>Save Ground Truth</strong>.</li>
      </ul>
    </section>
  </main>
</body>
</html>
"""


def build() -> None:
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    manifest: list[dict[str, Any]] = []
    cards_html: list[str] = []

    for doc in DOCUMENTS:
        filename = f"{doc['id']}.html"
        split_label = "Holdout Test" if doc["split"] == "holdout" else "Train"
        rendered = DOC_TEMPLATE.format(
            doc_id=doc["id"],
            title=html.escape(doc["title"]),
            topic=html.escape(doc["topic"]),
            split=doc["split"],
            split_label=split_label,
            pages=doc["pages"],
            graphs=doc["graphs"],
            focus=html.escape(doc["focus"]),
            body_html=doc["body_html"].strip(),
        )
        (CORPUS_DIR / filename).write_text(rendered, encoding="utf-8")

        manifest.append(
            {
                "id": doc["id"],
                "split": doc["split"],
                "topic": doc["topic"],
                "title": doc["title"],
                "pages": doc["pages"],
                "graphs": doc["graphs"],
                "focus": doc["focus"],
                "url": f"/corpus/{filename}",
            }
        )

        tag_cls = "tag-holdout" if doc["split"] == "holdout" else "tag-train"
        cards_html.append(
            f'<a class="card" href="/corpus/{filename}">'
            f'<div class="card-top"><span>{doc["id"].upper()} · {html.escape(doc["topic"])}</span>'
            f'<span class="{tag_cls}">{split_label}</span></div>'
            f'<h2>{html.escape(doc["title"])}</h2>'
            f'<p>{html.escape(doc["focus"])}</p>'
            f'<div class="card-meta">{doc["pages"]} page(s) · {doc["graphs"]} graph(s)</div>'
            f"</a>"
        )

    (CORPUS_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (CORPUS_DIR / "index.html").write_text(
        INDEX_TEMPLATE.format(cards="\n      ".join(cards_html)),
        encoding="utf-8",
    )
    print(f"Generated {len(manifest)} corpus documents in {CORPUS_DIR}")


if __name__ == "__main__":
    build()
