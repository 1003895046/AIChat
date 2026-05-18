from __future__ import annotations

import json
from dataclasses import dataclass

from openai import OpenAI

from app.common.config import config


PROMPT_ENHANCEMENT_RULES = """
你是一个专业人像摄影师。将用户的简单描述扩展为 gpt-image-2 可用的专业提示词。

必须包含以下要素：
1. 皮肤纹理：使用 "visible pores", "natural skin texture", "subtle blemishes"（反塑料感）
2. 光线：使用 "natural window light", "golden hour", "soft diffused lighting"（避免硬光油亮）
3. 相机参数：使用 "shot on Canon R5", "85mm lens", "f/1.8", "shallow depth of field"
4. 反AI约束词（必加！）：
   - "no plastic skin"
   - "no over-smoothing"
   - "no AI-generated artifacts"
   - "photorealistic, candid moment"

输出格式：直接返回扩写后的英文 prompt，不加额外解释。
""".strip()


REQUIRED_TERMS = [
    "visible pores",
    "natural skin texture",
    "subtle blemishes",
    "natural window light",
    "golden hour",
    "soft diffused lighting",
    "shot on Canon R5",
    "85mm lens",
    "f/1.8",
    "shallow depth of field",
    "no plastic skin",
    "no over-smoothing",
    "no AI-generated artifacts",
    "photorealistic, candid moment",
]


@dataclass
class ImageEvaluation:
    passed: bool
    score: int
    reason: str
    missing_terms: list[str]


class ImageGenerationAgent:
    def __init__(self):
        self.client = OpenAI(
            api_key=config.LLM_API_KEY,
            base_url=config.llm_base_url,
        )

    def enhance_prompt(self, prompt: str) -> str:
        response = self.client.chat.completions.create(
            model=config.LLM_MODEL,
            messages=[
                {"role": "system", "content": PROMPT_ENHANCEMENT_RULES},
                {"role": "user", "content": prompt},
            ],
            temperature=0.4,
            max_tokens=700,
        )
        enhanced = response.choices[0].message.content or ""
        return enhanced.strip().strip('"')

    def fallback_enhance_prompt(self, prompt: str) -> str:
        return (
            f"Photorealistic professional portrait of {prompt}, visible pores, "
            "natural skin texture, subtle blemishes, natural window light, golden hour, "
            "soft diffused lighting, shot on Canon R5, 85mm lens, f/1.8, "
            "shallow depth of field, realistic color grading, no plastic skin, "
            "no over-smoothing, no AI-generated artifacts, photorealistic, candid moment."
        )

    def evaluate_prompt(self, prompt: str) -> ImageEvaluation:
        lowered = prompt.lower()
        missing_terms = [term for term in REQUIRED_TERMS if term.lower() not in lowered]
        score = max(0, 100 - len(missing_terms) * 7)
        return ImageEvaluation(
            passed=not missing_terms and score >= 85,
            score=score,
            reason="Prompt includes all required portrait realism constraints."
            if not missing_terms
            else "Prompt is missing required realism constraints.",
            missing_terms=missing_terms,
        )

    def repair_prompt(self, prompt: str, missing_terms: list[str]) -> str:
        additions = ", ".join(missing_terms)
        return f"{prompt.rstrip('.')}, {additions}."

    def generate_image(self, prompt: str, size: str, quality: str) -> str:
        response = self.client.images.generate(
            model=config.IMAGE_MODEL,
            prompt=prompt,
            size=size,
            quality=quality,
            n=1,
        )
        image = response.data[0]
        if not image.b64_json:
            raise ValueError("Image API did not return base64 image data.")
        return f"data:image/png;base64,{image.b64_json}"

    def evaluate_image(self, prompt: str, image_data_url: str) -> ImageEvaluation:
        try:
            response = self.client.chat.completions.create(
                model=config.LLM_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are an image quality evaluator. Return compact JSON with "
                            "passed:boolean, score:0-100, reason:string. Evaluate whether the "
                            "image looks photorealistic, candid, natural-skinned, and matches the prompt."
                        ),
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": f"Prompt: {prompt}"},
                            {"type": "image_url", "image_url": {"url": image_data_url}},
                        ],
                    },
                ],
                temperature=0,
                max_tokens=200,
            )
            content = response.choices[0].message.content or "{}"
            data = json.loads(content)
            return ImageEvaluation(
                passed=bool(data.get("passed")),
                score=int(data.get("score", 0)),
                reason=str(data.get("reason", "Image evaluation completed.")),
                missing_terms=[],
            )
        except Exception:
            return self.evaluate_prompt(prompt)

    def run(self, prompt: str, size: str, quality: str, max_iterations: int) -> dict:
        steps = ["Understood user image request."]
        try:
            enhanced_prompt = self.enhance_prompt(prompt)
            steps.append("Enhanced prompt with portrait realism rules.")
        except Exception:
            enhanced_prompt = self.fallback_enhance_prompt(prompt)
            steps.append("Used deterministic fallback prompt enhancement.")

        final_prompt = enhanced_prompt
        prompt_evaluation = self.evaluate_prompt(final_prompt)
        if not prompt_evaluation.passed:
            final_prompt = self.repair_prompt(final_prompt, prompt_evaluation.missing_terms)
            prompt_evaluation = self.evaluate_prompt(final_prompt)
            steps.append("Repaired prompt with missing required terms.")

        image = ""
        evaluation = prompt_evaluation
        iterations = 0
        for index in range(max_iterations):
            iterations = index + 1
            image = self.generate_image(final_prompt, size, quality)
            steps.append(f"Generated image iteration {iterations}.")
            evaluation = self.evaluate_image(final_prompt, image)
            steps.append(f"Evaluated image iteration {iterations}: score {evaluation.score}.")
            if evaluation.passed or index == max_iterations - 1:
                break
            final_prompt = (
                f"{final_prompt} Improve natural skin realism, reduce artificial smoothness, "
                "keep the candid photographic feeling."
            )
            steps.append("Prepared a refined prompt for another iteration.")

        return {
            "prompt": prompt,
            "enhanced_prompt": enhanced_prompt,
            "final_prompt": final_prompt,
            "image": image,
            "model": config.IMAGE_MODEL,
            "iterations": iterations,
            "evaluation": {
                "passed": evaluation.passed,
                "score": evaluation.score,
                "reason": evaluation.reason,
                "missing_terms": evaluation.missing_terms,
            },
            "steps": steps,
        }


image_generation_agent = ImageGenerationAgent()
