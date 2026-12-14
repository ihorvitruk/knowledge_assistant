import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AnswerText } from "../src/AnswerText";

const html = (text: string) => render(<AnswerText text={text} />).container;

describe("AnswerText", () => {
  it("renders bold and list Markdown", () => {
    const box = html("Intro\n\n- **Friction:** drill [2]\n- **Spark:** flint [4]");
    expect(box.querySelectorAll("strong")).toHaveLength(2);
    expect(box.querySelectorAll("li")).toHaveLength(2);
    expect(box.textContent).not.toContain("**");
  });

  it("draws [n] marks as badges that carry their source number", () => {
    const badges = [...html("One [1]. Two [2][3].").querySelectorAll(".cite")];
    expect(badges.map((b) => [b.textContent, b.getAttribute("data-source")])).toEqual([["1", "1"], ["2", "2"], ["3", "3"]]);
  });

  it("keeps single line breaks (the model writes lines starting with a bullet sign)", () => {
    expect(html("• a\n• b").querySelectorAll("br")).toHaveLength(1);
  });

  it("does not render raw HTML and drops javascript links", () => {
    const box = html("<img src=x onerror=alert(1)> [x](javascript:alert(1)) [ok](https://example.com)");
    expect(box.querySelector("img")).toBeNull();
    expect(box.querySelector("a[href^='javascript']")).toBeNull();
    expect(box.querySelector("a[href='https://example.com']")).not.toBeNull();
  });
});
