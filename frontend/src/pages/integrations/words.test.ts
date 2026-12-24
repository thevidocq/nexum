import { beforeAll, describe, expect, it } from "vitest";
import i18n from "../../i18n";
import { fieldName, fieldValue, testAnswer } from "./words";

describe("the words of the integrations", () => {
  beforeAll(async () => { await i18n.changeLanguage("it"); });

  it("are in the user's language, and as they came when unknown", () => {
    expect(fieldName("Last analysis", i18n.t)).toBe("Ultima analisi");
    expect(fieldName("u_custom.field", i18n.t)).toBe("u_custom.field");
    expect(fieldValue("Not flagged", i18n.t)).toBe("Nessuna segnalazione");
    expect(fieldValue("AS203020 HostRoyale Technologies", i18n.t)).toBe("AS203020 HostRoyale Technologies");
    expect(fieldValue("0 malicious, 2 suspicious of 92 engines", i18n.t)).toBe("0 malevoli e 2 sospetti su 92 motori");
    expect(fieldValue("https://a.test/x: y", i18n.t)).toBe("https://a.test/x: y");
    expect(testAnswer("Connected: devices readable", i18n.t)).toBe("Collegata");
  });
});
