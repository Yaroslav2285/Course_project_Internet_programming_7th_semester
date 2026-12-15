/**
 * Компонент безопасного отображения unified diff с цветовой подсветкой строк.
 * Использует исключительно текстовый рендеринг React без dangerouslySetInnerHTML (защита от XSS).
 */

import React from "react";

interface DiffViewerProps {
  diffText: string;
}

export const DiffViewer: React.FC<DiffViewerProps> = ({ diffText }) => {
  const lines = diffText.split("\n");

  return (
    <div className="code-box" role="region" aria-label="Просмотр изменений unified diff">
      {lines.map((line, index) => {
        let cls = "diff-line";
        if (line.startsWith("+") && !line.startsWith("+++")) {
          cls += " diff-add";
        } else if (line.startsWith("-") && !line.startsWith("---")) {
          cls += " diff-del";
        } else if (line.startsWith("@@")) {
          cls += " diff-hunk";
        }
        return (
          <div key={index} className={cls}>
            {line || " "}
          </div>
        );
      })}
    </div>
  );
};
