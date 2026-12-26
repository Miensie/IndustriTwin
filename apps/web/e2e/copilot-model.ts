import { createServer, type Server } from "node:http";

// Faux modèle de langage : répond sur l'adresse ANTHROPIC_URL de l'API pendant le parcours.
// Les outils, les contrôles, le calcul et ses résultats sont réels ; seules les phrases et les
// décisions du modèle sont écrites d'avance.
type Block = { type: string; text?: string; content?: string; name?: string };
type Request = { messages: { role: string; content: Block[] }[] };

const q = (value: number, unit: string) => ({ value, unit, source: "user" });
const SPEC = {
  model: {
    kind: "kinetics",
    unit: "mol/m**3",
    temperature: q(25, "degC"),
    species: { A: q(1, "mol/m**3") },
    reactions: [
      {
        equation: "A ->",
        rate: {
          expression: "k * A",
          unit: "mol/m**3/s",
          parameters: { k: q(0.01, "1/s") },
          source: "user",
        },
      },
    ],
  },
  study: { horizon: q(100, "s"), n_points: 11 },
};

function reply({ messages }: Request): object {
  const last = messages.at(-1)!.content.at(-1)!;
  const callTool = (name: string, input: object) => ({
    type: "tool_use",
    id: `toolu_${name}_${messages.length}`,
    name,
    input,
  });
  if (last.type !== "tool_result") {
    const run = JSON.stringify(messages).match(/run ([0-9a-f-]{36}) /)?.[1];
    return run ? callTool("get_run", { run_id: run }) : callTool("list_projects", {});
  }
  const called = messages.at(-2)!.content.find((b) => b.type === "tool_use")!.name;
  const result = JSON.parse(last.content!);
  switch (called) {
    case "list_projects":
      return callTool("create_spec_study", { project_id: result[0].id, name: "Décroissance", spec: SPEC });
    case "create_spec_study":
      return callTool("create_scenario", { study_version_id: result.version_id, name: "Référence" });
    case "create_scenario":
      return callTool("start_run", { scenario_id: result.scenario_id });
    case "get_run": {
      const value = result.series.A.last.toPrecision(3);
      return { type: "text", text: `A vaut ${value} mol/m³, contre 0.42 attendu.` };
    }
    default:
      return { type: "text", text: "Le calcul est prêt : confirmez le lancement." };
  }
}

export async function copilotModel(): Promise<Server> {
  const server = createServer((request, response) => {
    let body = "";
    request.on("data", (chunk) => (body += chunk));
    request.on("end", () => {
      response.setHeader("content-type", "application/json");
      response.end(JSON.stringify({ content: [reply(JSON.parse(body) as Request)], usage: {} }));
    });
  });
  await new Promise<void>((ready) => server.listen(8099, "127.0.0.1", ready));
  return server;
}
