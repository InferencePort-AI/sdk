import assert from "node:assert/strict";
import { test } from "node:test";

import { InferencePort } from "../dist/index.js";

test("a key that cannot be sent is refused without showing it", () => {
  for (const apiKey of ["ipa_live_a\nsecret", "ipa_live_ключ"]) {
    assert.throws(() => new InferencePort({ apiKey }), (error) => /cannot be sent/.test(error.message) && !/ipa_live/.test(error.message));
  }
  new InferencePort({ apiKey: " ipa_live_abc-_.= \n" });
});
