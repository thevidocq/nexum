# A new customer from scratch

The steps to bring a customer into Nexum, in the right order. The Tenant admin does them.

```flow
lanes: Administrator, Nexum
org 1.1! building Creates the organization | Name and short code.
source 1.2! plug Adds the source | SIEM, credentials and severity.
test 2.3 check-circle Test connection | Credentials and permissions.
import 2.4 download First import | The last hours, as many as you choose.
tools 1.5! layers Integrations | EDR, identity, tickets, reputation.
mentis 1.6! file Mentis customer | Procedures and assets, if you use Mentis.
users 1.7! users Assigns the analysts | Who sees this customer.
guard 1.8! shield Guardrails and rules | Limits and rules of the customer.
auto 1.9! spark Automatic analysis | From which severity it starts on its own.
check 1.10! activity Final check | In System status.
org > source
source > test
test > source : To correct
test > import
import > tools
tools > mentis
mentis > users
users > guard
guard > auto
auto > check
```

## 1. Create the organization

*Organizations › New organization*. The code is short and upper case, for example *BO* or *ACME*.

## 2. Add the source

In the **Sources** tab press *Add source*, choose the type and enter the credentials. Under the form you find the **minimum permissions** to ask the customer for. Then:

- **Minimum severity:** below it, incidents are not imported.
- **First import, hours back:** how much to recover at the first read, up to 720 hours.
- **Severity mapping:** check it at once, it changes how you read the whole queue.

Press **Test connection** before turning it on.

## 3. Connect the other systems

In the **Integrations** tab add EDR, identity, ticketing and threat intelligence. They are not required, but each one answers questions that logs alone leave open. Use **Try a lookup** to check them.

If you use Mentis, choose the **Mentis customer** in *AI analysis › Knowledge*.

## 4. Give people access

In *Users and roles* assign the organization to the analysts. Those with *All organizations* see it already.

## 5. Set limits and instructions

- *AI analysis › Investigation:* write what is normal for this customer, for example "sign-ins from Switzerland are the Lugano branch".
- *Guardrails › New rule:* for delicate systems, for example *Domain Controller involved → an analyst always decides*.

## 6. Turn on automatic analysis

Do it **last**, after looking at some verdicts started by hand. Begin with *High* and go lower when the results convince you.

## 7. Check

In *System status* the source must be *Operational* and so must the AI model.
