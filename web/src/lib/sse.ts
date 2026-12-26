/** Server-sent events from a POST, which EventSource can't send. Chunks may split anywhere. */
export function eventParser(on: (event: string, data: Record<string, unknown>) => void) {
  let buffer = "";
  let name = "message";
  let data: string[] = [];
  return (chunk: string) => {
    buffer += chunk;
    for (let end = buffer.indexOf("\n"); end >= 0; end = buffer.indexOf("\n")) {
      const line = buffer.slice(0, end).replace(/\r$/, "");
      buffer = buffer.slice(end + 1);
      if (line === "") {
        if (data.length) on(name, JSON.parse(data.join("\n")) as Record<string, unknown>);
        name = "message";
        data = [];
      } else if (line.startsWith("event:")) name = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
    }
  };
}
