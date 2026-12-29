# States and outcomes

## Closing outcomes

| Outcome | Criterion | Example |
| --- | --- | --- |
| **True positive – malicious** | Actual attack or compromise | Sign-in with stolen credentials, followed by a mail forwarding rule |
| **True positive – authorised activity** | Activity detected correctly and authorised | Scan performed by the corporate scanner |
| **Benign** | Expected behaviour, correct detection | Sign-in from abroad by an employee on a business trip |
| **False positive** | Incorrect detection: the reported event did not occur | The rule misinterprets a field |
| **Duplicate** | Same event as another alarm | Requires the original alarm |

**Undetermined** is not a closing outcome. The agent proposes it when the data is insufficient: the final outcome is set by the analyst.

### Selection criteria

- **Authorised activity or benign:** with a documented authorisation (ticket, change, confirmation by the contact) the outcome is *authorised activity*. If the behaviour is ordinary, without a specific authorisation, the outcome is *benign*.
- **Benign or false positive:** if the event occurred the outcome is *benign*. If the rule reported an event that never occurred the outcome is *false positive*.
- **Unsuccessful attack:** the outcome is *malicious*. The closing note must state that the attack was blocked.

The accuracy of the outcome affects later investigations: the agent considers the false positives already closed when assessing new alarms of the same rule.

## Alarm states

*New*, *In series*, *In charge*, *Waiting for organization*, *Escalated*, *Closed*. Definitions and transitions are in [Alarm lifecycle](?topic=flow-states).

## Severity levels

| Severity | Indication |
| --- | --- |
| **Critical** | Damage under way or imminent: ransomware, control of a domain |
| **High** | Probable compromise: immediate handling |
| **Medium** | Suspicious activity: verification within the shift |
| **Low** | Limited probability or impact |

The severity originates from the SIEM and is converted through the source's mapping. A rule of the organization can raise it. The agent can only **propose** a different value.

## Verdict states

| State | Meaning |
| --- | --- |
| **To approve** | Complete, awaiting the analyst's decision |
| **Requires an analyst** | Contains elements to be examined |
| **In the case** | The decision is taken with the verdict of the case |
| **Approved**, **Rejected** | Decision recorded, with author and time |
| **Superseded** | The reference alarm no longer belongs to the case: a new analysis is required |
