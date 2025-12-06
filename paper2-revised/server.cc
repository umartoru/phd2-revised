//
// Server.cc
// Federated Learning Orchestrator with Robust Aggregation
//

#include <omnetpp.h>
#include "FederatedMessage_m.h"

using namespace omnetpp;

struct UpdateInfo {
    int clientId;
    double accuracy;
};

class Server : public cSimpleModule
{
private:
    int numClients;
    simtime_t aggregationDelay;
    int currentRound = 0;
    int updatesReceived = 0;
    std::vector<UpdateInfo> receivedUpdates;

protected:
    virtual void initialize() override;
    virtual void handleMessage(cMessage *msg) override;
    virtual void startNextRound();
    virtual void performRobustAggregation();
};

Define_Module(Server);

void Server::initialize()
{
    numClients = par("numClients");
    aggregationDelay = par("aggregationDelay");
    startNextRound();
}

void Server::handleMessage(cMessage *msg)
{
    if (msg->isSelfMessage()) {
        if (strcmp(msg->getName(), "robust_aggregation_done") == 0) {
            EV << "--- Robust Aggregation completed ---\n";
            performRobustAggregation();
            startNextRound();
        }
        delete msg;
    } else {
        LocalUpdate *lUpdate = dynamic_cast<LocalUpdate*>(msg);
        if (lUpdate && lUpdate->getRound() == currentRound) {
            updatesReceived++;
            EV << "Round " << currentRound << ": Update from Client " << lUpdate->getSenderId()
               << " (Acc: " << lUpdate->getAccuracy() << "). "
               << updatesReceived << "/" << numClients << " received.\n";

            receivedUpdates.push_back({lUpdate->getSenderId(), lUpdate->getAccuracy()});

            if (updatesReceived >= numClients) {
                EV << "All updates received. Scheduling robust aggregation...\n";
                scheduleAt(simTime() + aggregationDelay, new cMessage("robust_aggregation_done"));
            }
        }
        delete msg;
    }
}

void Server::startNextRound()
{
    currentRound++;
    updatesReceived = 0;
    receivedUpdates.clear();
    EV << "\n===== Starting FL Round " << currentRound << " =====\n";

    GlobalModel *gModel = new GlobalModel("GlobalModel");
    gModel->setRound(currentRound);
    gModel->setSenderId(0);
    gModel->setModelSize(10000);

    for (int i = 0; i < numClients; i++) {
        send(gModel->dup(), "port_out", i);
    }
    delete gModel;
}

void Server::performRobustAggregation()
{
    const double threshold = 0.8;
    int validCount = 0;

    EV << "Robust Aggregation (Threshold = " << threshold << "):\n";
    for (const auto& u : receivedUpdates) {
        if (u.accuracy >= threshold) {
            validCount++;
            EV << " √ Client " << u.clientId << " (Acc: " << u.accuracy << ")\n";
        } else {
            EV << " ✗ Client " << u.clientId << " REJECTED (Acc: " << u.accuracy << ")\n";
        }
    }

    recordScalar("round", currentRound);
    recordScalar("validUpdates", validCount);
    EV << "→ Valid updates: " << validCount << "/" << receivedUpdates.size() << "\n";
}
