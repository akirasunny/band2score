import assert from "node:assert/strict";
import test from "node:test";
import { configurations, emptyDrafts, fields } from "../app/config.ts";

test("default, blank and formatted empty editors are omitted", () => {
  const empty = { configs: {}, errors: {} };
  assert.deepEqual(configurations(emptyDrafts(), true), empty);
  assert.deepEqual(configurations({
    metadata: { text: "[ \n ]" }, staff: { text: " " }, kit: { text: "{ }" },
  }, true), empty);
});

test("each active example is forwarded verbatim, including precision and whitespace", () => {
  const drafts = emptyDrafts();
  for (const field of fields) drafts[field.key].text = field.example;
  drafts.metadata.text = ' [ {"kind":"tempo","tick":0,"bpm":67.1234567890123456789} ]\n';
  const { configs, errors } = configurations(drafts, true);
  assert.deepEqual(errors, {});
  for (const field of fields) assert.equal(configs[field.key], drafts[field.key].text);
  assert.equal(configurations(drafts, false).configs.kit, undefined);
});

test("invalid JSON includes a location and disabled kit errors do not block conversion", () => {
  const drafts = emptyDrafts();
  drafts.kit.text = "{\n  !}";
  assert.match(configurations(drafts, true).errors.kit, /line 2, column 3/);
  assert.deepEqual(configurations(drafts, false), { configs: {}, errors: {} });
  drafts.kit = { text: "{}", importError: "Unreadable file" };
  assert.equal(configurations(drafts, true).errors.kit, "Unreadable file");
});

test("null and incorrect shapes are rejected in every editor", () => {
  for (const field of fields) {
    for (const text of ["null", field.key === "metadata" ? "{}" : "[]"]) {
      const drafts = emptyDrafts();
      drafts[field.key].text = text;
      assert.match(configurations(drafts, true).errors[field.key], /Expected a JSON/);
    }
  }
});
